#!/usr/bin/env python3
"""Matched video MCQs using Argon Interactions and TRACER's released agent.

plan/run --manifest FILE --tracer-repo DIR [--out NEW_DIR]
score --run DIR --references FILE --tracer-repo DIR --out NEW_FILE

Manifest: {schema_version:1, references_sha256, source:{path,sha256,duration_seconds,media_kind,url?},
tracer_store:{path,sha256}, questions:[{id,question,options:{A:...,B:...}}]}.
Paths are relative to the manifest. store_fingerprint() hashes the completed
store's manifest, build result, ledger, stays, perception, reports and timelines.
References are a separate {question_id: correct_letter} JSON object; inference
never opens it. Fixed option order is a pilot, not the paper's position rotation.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

try:
    from . import agentic_video
    from .model_ledger import ModelLedger, _safe
    from .prepare_video import DEFAULT_TRACER_REPO, inspect_media, sha256_file
except ImportError:
    import agentic_video
    from model_ledger import ModelLedger, _safe
    from prepare_video import DEFAULT_TRACER_REPO, inspect_media, sha256_file

MODEL = agentic_video.MODEL
UPSTREAM = "e19c9a2cb937e18c3822153c8ebf364d5471142d"
ARMS = ("agentic", "tracer")
COUNTERS = ("prompt_token_count", "candidates_token_count", "thoughts_token_count",
            "cached_content_token_count", "total_token_count")


def read(path):
    return json.loads(Path(path).read_text())


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def save(path, value):
    with Path(path).open("x") as handle:
        json.dump(_safe(value), handle, indent=2)


def store_fingerprint(store):
    store = Path(store)
    paths = [store / name for name in ("manifest.json", "build-result.json", "model-calls.jsonl", "stays.csv")]
    for name in ("perception", "reports", "timelines"):
        files = sorted(path for path in (store / name).rglob("*") if path.is_file())
        if not files:
            raise ValueError(f"Missing completed store files: {name}")
        paths.extend(files)
    return digest({str(path.relative_to(store)): sha256_file(path) for path in paths})


def upstream(repo):
    repo = Path(repo).resolve()
    revision = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"], text=True).strip()
    if revision != UPSTREAM or dirty:
        raise ValueError("Use the clean pinned TRACER checkout.")
    sys.path.insert(0, str(repo))
    from tracer import config
    if config.REPO_ROOT.resolve() != repo:
        raise ValueError("An imported TRACER package comes from another checkout; use a fresh process.")
    return revision


def ledger_usage(path):
    records = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    calls = [row for row in records if row.get("operation") == "models.generate_content"]
    return {"model_calls": len(calls), "models_served": sorted({r["model_served"] for r in calls if r.get("model_served")}),
            "usage": {key: sum(values) if values and all(type(v) is int for v in values) else None
                      for key in COUNTERS for values in [[(r.get("usage_metadata") or {}).get(key) for r in calls]]},
            "cost_usd": None, "files_operations": [r for r in records if r.get("operation", "").startswith("files.")]}


def configure_tracer(prepared):
    """Check effective upstream paths/settings before either arm can spend money."""
    os.environ.update(TRACER_DATA_ROOT=prepared["store_path"], TRACER_LOCAL_TZ="UTC", GEMINI_AUTH="api_key", VIDEO_TOOL_MODEL=MODEL)
    from tracer import config, data
    from tracer.harness import agent
    from tracer.tools import common, video
    data.reset_caches()
    common.reset_caches()
    if (config.REPO_ROOT.resolve() != Path(prepared["tracer_repo"]) or config.data_root() != Path(prepared["store_path"])
        or data.video_base(prepared["patient_id"]).resolve() != Path(prepared["store_path"]) / "video"
        or data.timeline_json(prepared["patient_id"]).resolve().parent != Path(prepared["store_path"]) / "timelines"):
        raise ValueError("The imported TRACER package or effective data paths do not match the frozen store.")
    if video.VIDEO_TOOL_MODEL != MODEL or video.DEFAULT_FPS != 5 or agent.MAX_TOOL_CALLS != 25 or agent.PROMPT_VARIANT != "guided":
        raise ValueError("Unexpected imported TRACER settings; use a fresh process with default harness settings.")


def tracer_registry(prepared):
    from tracer.harness.registry import build_registry
    try:
        from .tracer_report_tools import adapt_report_tools
    except ImportError:
        from tracer_report_tools import adapt_report_tools
    store = Path(prepared["store_path"])
    return adapt_report_tools(build_registry(), read(store / "manifest.json"), store)


def plan(manifest_path, tracer_repo=DEFAULT_TRACER_REPO, inspector=None):
    manifest_path = Path(manifest_path).resolve()
    manifest = read(manifest_path)
    if set(manifest) != {"schema_version", "source", "tracer_store", "questions", "references_sha256"} or manifest["schema_version"] != 1:
        raise ValueError("Invalid inference manifest; references must be held separately.")
    if not isinstance(manifest["references_sha256"], str) or len(manifest["references_sha256"]) != 64 or any(c not in "0123456789abcdef" for c in manifest["references_sha256"]):
        raise ValueError("Freeze the held-out reference file SHA-256 before inference.")
    source = manifest["source"]
    if source["media_kind"] not in {"fictional", "synthetic", "published"}:
        raise ValueError("Blocked: use fictional, synthetic or published footage; private patient sources are not supported by this adapter.")
    if source["media_kind"] == "published" and not str(source.get("url", "")).strip():
        raise ValueError("Published footage requires its source URL in the frozen manifest.")
    video = (manifest_path.parent / source["path"]).resolve()
    store = (manifest_path.parent / manifest["tracer_store"]["path"]).resolve()
    if not video.is_file() or sha256_file(video) != source["sha256"]:
        raise ValueError("Source bytes do not match the frozen SHA-256.")
    if video.suffix.lower() not in agentic_video.MIME_TYPES or not 0 < video.stat().st_size <= agentic_video.MAX_FILE_BYTES:
        raise ValueError("Source format/size is unsupported by the direct-video arm.")
    if inspector is None:
        from imageio_ffmpeg import get_ffmpeg_exe
        inspector = lambda path: inspect_media(get_ffmpeg_exe(), path)
    media = inspector(video)
    duration = source["duration_seconds"]
    if type(duration) not in {int, float} or not math.isfinite(duration) or duration <= 0 or abs(media["duration_seconds"] - duration) > .01:
        raise ValueError("Source duration differs from the frozen manifest.")
    if store_fingerprint(store) != manifest["tracer_store"]["sha256"]:
        raise ValueError("TRACER store content changed after the manifest was frozen.")
    prepared, build = read(store / "manifest.json"), read(store / "build-result.json")
    if (build.get("status") != "completed" or build.get("model_requested") != MODEL or build.get("upstream_commit") != upstream(tracer_repo)
        or build.get("prepared_manifest_sha256") != sha256_file(store / "manifest.json")
        or prepared.get("clinical_data_supplied") is not False or prepared.get("media_kind") != source["media_kind"]
        or prepared["source"]["sha256"] != source["sha256"] or build.get("ledger_recording_errors", 0)
        or (source["media_kind"] == "published" and prepared["source"].get("url") != source["url"])):
        raise ValueError("The completed TRACER store does not match this source, model or pinned code.")
    cursor = 0
    for clip in prepared["clips"]:
        path = (store / "video" / clip["video_id"]).resolve()
        if (any(type(clip[key]) not in {int, float} or not math.isfinite(clip[key]) for key in ("source_start_seconds", "source_end_seconds"))
            or not path.is_relative_to((store / "video").resolve()) or sha256_file(path) != clip["sha256"]
            or abs(clip["source_start_seconds"] - cursor) > .01 or clip["source_end_seconds"] <= cursor
            or clip["has_audio"] != media["has_audio"]):
            raise ValueError("TRACER clips differ in bytes, intervals or audio availability.")
        cursor = clip["source_end_seconds"]
    if (abs(cursor - duration) > .01 or prepared["selection"]["start_seconds"] != 0
        or abs(prepared["selection"]["end_seconds"] - duration) > .01
        or abs(prepared["selection"]["duration_seconds"] - duration) > .01):
        raise ValueError("Both arms must cover the entire same source interval.")
    questions = manifest["questions"]
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise ValueError("Questions need unique IDs.")
    for q in questions:
        opts = q.get("options", {})
        if (set(q) != {"id", "question", "options"} or type(q["id"]) is not int or q["id"] < 0 or not isinstance(opts, dict)
            or not isinstance(q["question"], str) or not q["question"].strip() or len(q["question"]) > 2000
            or not 2 <= len(opts) <= 8 or set(opts) != set("ABCDEFGH"[:len(opts)])
            or any(not isinstance(v, str) or not v.strip() or len(v) > 1500 for v in opts.values())
            or len({v.strip().casefold() for v in opts.values()}) != len(opts)):
            raise ValueError("Invalid frozen question/options or a reference answer in inference input.")
    build_accounting = ledger_usage(store / "model-calls.jsonl")
    build_accounting["elapsed_seconds"] = ((datetime.fromisoformat(build["finished_at_utc"]) - datetime.fromisoformat(build["started_at_utc"])).total_seconds()
                                            if build.get("finished_at_utc") and build.get("started_at_utc") else None)
    prepared_plan = {"ready": True, "manifest": manifest, "manifest_sha256": sha256_file(manifest_path),
            "source_path": str(video), "store_path": str(store), "patient_id": prepared["patient_id"],
            "upstream_revision": UPSTREAM, "tracer_repo": str(Path(tracer_repo).resolve()), "model_requested": MODEL, "has_audio": media["has_audio"],
            "sdk_version": version("google-genai"), "adapter_sha256": sha256_file(Path(__file__)),
            "tracer_encoding": prepared.get("encoding"), "tracer_clips_have_audio": all(c["has_audio"] for c in prepared["clips"]),
            "build_accounting": build_accounting,
            "limitations": ["One source, fixed option and arm order; not the paper's rotated evaluation or a clinical/population accuracy claim.",
                "Same source content; TRACER uses transcoded clips and a 5-fps video tool, direct Argon uses native agentic navigation.",
                "TRACER generation defaults and direct medium-thinking/8192-token cap are different; this is not a compute-matched ablation.",
                "Indexing is a separate one-time cost. Missing usage and invoice dollars remain unknown."]}
    configure_tracer(prepared_plan)
    registry, provenance = tracer_registry(prepared_plan)
    patient = prepared_plan["patient_id"]
    listed = registry["list_hourly_reports"].handler({}, patient, MODEL)
    expected_hours = {(t.date().isoformat(), t.hour) for clip in prepared["clips"]
                      for t in [datetime.fromisoformat(clip["synthetic_minute_utc"].replace("Z", "+00:00")).astimezone(timezone.utc)]}
    if {(r["date"], r["hour"]) for r in listed.get("reports", [])} != expected_hours:
        raise ValueError("Built reports are not discoverable for every recorded source hour.")
    for date, hour in sorted(expected_hours):
        result = registry["get_hourly_report"].handler({"date": date, "hour": hour}, patient, MODEL)
        if result.get("error") or not result.get("markdown", "").strip():
            raise ValueError("A discovered report cannot be retrieved before inference.")
    prepared_plan["report_tool_adapter"] = provenance
    return prepared_plan


def question_prompt(question, prepared):
    from tracer.harness.agent import build_message
    source = prepared["manifest"]["source"]
    return (f"This is {source['media_kind']} demonstration footage, not a patient chart. "
            f"The complete source spans 0–{source['duration_seconds']:g} seconds. Audio availability: {prepared['has_audio']}. "
            "The TRACER clock 2000-01-01 00:00 UTC maps to source second 0; calendar dates are indexing keys. "
            "No EHR or second camera is supplied. Cite supporting source-relative intervals in HH:MM:SS. "
            "Distinguish visibly observed actions from dialogue/narration and state uncertain evidence. "
            "Do not assume people across edits are the same person. Then select the option as instructed below.\n\n"
            + build_message(SimpleNamespace(**question)))


def run_agentic(prompt, prepared, folder):
    result = agentic_video.analyze_agentic_video(Path(prepared["source_path"]), folder / "provider",
        media_kind="general" if prepared["manifest"]["source"]["media_kind"] == "published" else prepared["manifest"]["source"]["media_kind"], prompt_override=prompt)
    return {"answer": (folder / "provider/analysis.md").read_text(),
            "status": "failed" if result.get("recording_errors") or result.get("interaction_recording_errors") else result["status"],
            "provider": result, "usage": result.get("usage"), "models_served": [result.get("model_returned")], "cost_usd": None}


def run_tracer(prompt, prepared, folder, *, extra_tools=()):
    configure_tracer(prepared)
    os.environ.update(TRACER_RESULTS_ROOT=str(folder), TRACER_CACHE_ROOT=str(folder / "cache"))
    from tracer import config
    from tracer.backends import gemini
    from tracer.harness import agent, prompt_cache
    from tracer.harness.configs import resolve
    from tracer.tools import video
    registry, provenance = tracer_registry(prepared)
    if provenance != prepared["report_tool_adapter"]:
        raise ValueError("Report-tool adapter changed after the run plan was frozen.")
    allowed = resolve("reports_video")
    for tool in extra_tools:
        if tool.name in registry or tool.name != tool.declaration.name:
            raise ValueError("An extension must declare a new, matching tool name.")
        registry[tool.name] = tool
        allowed.append(tool.name)
    ledger = ModelLedger(folder / "model-calls.jsonl")
    client = gemini.get_gemini_client()
    original_generate = client.models.generate_content
    ledger.instrument(client, role="question_agent")
    original_factory, original_cache = gemini.get_files_client, prompt_cache.get_or_create

    def no_cache(client, model, system_prompt, tools):
        (folder / "system-prompt.txt").write_text(system_prompt)
        return None

    gemini.get_files_client = ledger.instrument_factory(original_factory, role="video_tool", include_files=True)
    prompt_cache.get_or_create = no_cache
    try:
        output = agent.run_ablated(prompt, prepared["patient_id"], allowed, MODEL, registry, max_turns=25)
    finally:
        gemini.get_files_client, prompt_cache.get_or_create = original_factory, original_cache
        client.models.generate_content = original_generate
    accounting = ledger_usage(ledger.path)
    uncertain = any("timeout" in str(call.get("response", {}).get(view, {}).get("error", "")).lower()
                    for call in output.get("tool_calls", []) if call.get("name") == "query_video_minute" for view in ("left_view", "right_view"))
    if uncertain:
        accounting["usage"] = dict.fromkeys(COUNTERS)  # Upstream timed-out worker calls can still be running/billed.
    files = accounting["files_operations"]
    uploaded = {r.get("response", {}).get("name") for r in files if r["operation"] == "files.upload" and r.get("api_accepted")}
    deleted = {r["request"]["kwargs"].get("name") for r in files if r["operation"] == "files.delete" and r.get("api_accepted")}
    return {"answer": output.get("reply", ""), "status": "incomplete" if uncertain else "failed" if output.get("error") or ledger.recording_errors else "completed",
            "agent": output, **accounting, "recording_errors": ledger.recording_errors,
            "report_tool_adapter": provenance,
            "accounting_incomplete": uncertain, "unresolved_file_uploads": sorted(uploaded - deleted - {None}), "remote_deletion_verified": False,
            "settings": {"tool_config": "reports_video", "max_turns": 25, "tool_call_threshold": 25,
                         "extension_tools": [tool.name for tool in extra_tools],
                         "prompt_cache": False, "sampling": "upstream provider defaults", "video_fps": video.DEFAULT_FPS,
                         "malformed_call_retries": agent.MAX_MALFORMED_RETRIES, "outer_attempt_retries": 0,
                         "repo_root": str(config.REPO_ROOT), "data_root": str(config.data_root())},
            "system_prompt_sha256": sha256_file(folder / "system-prompt.txt")}


def run(manifest, out, tracer_repo=DEFAULT_TRACER_REPO, *, runners=None, inspector=None, extensions=None):
    out = Path(out)
    if out.exists():
        raise ValueError("Run directory exists; automatic resume and retry are disabled.")
    prepared = plan(manifest, tracer_repo, inspector)
    runners = runners or {"agentic": run_agentic, "tracer": run_tracer}
    if not runners or any(arm not in (*ARMS, "tracer_recursive") for arm in runners):
        raise ValueError("Unknown benchmark arm.")
    prepared["arms"] = list(runners)
    if extensions is not None:
        prepared["extensions"] = extensions
    out.mkdir(parents=True, exist_ok=False)
    save(out / "plan.json", prepared)
    for q in prepared["manifest"]["questions"]:
        prompt = question_prompt(q, prepared)
        for arm in prepared["arms"]:
            folder = out / f"q{q['id']}" / arm
            folder.mkdir(parents=True)
            (folder / "prompt.txt").write_text(prompt)
            save(folder / "started.json", {"model": MODEL, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()})
            start = time.perf_counter()
            try:
                result = runners[arm](prompt, prepared, folder)
            except Exception as exc:
                artifacts = [str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()]
                accounting = ledger_usage(folder / "model-calls.jsonl") if (folder / "model-calls.jsonl").exists() else {}
                provider = read(folder / "provider/result.json") if (folder / "provider/result.json").exists() else None
                save(folder / "outcome.json", {"status": "failed", "error_class": type(exc).__name__,
                     "answer": "", "elapsed_seconds": time.perf_counter() - start, "artifacts": artifacts,
                     "usage": provider.get("usage") if provider else None, "provider": provider, **accounting})
                raise  # Preserve the attempt; never resubmit an uncertain billed request.
            save(folder / "outcome.json", {**result, "elapsed_seconds": time.perf_counter() - start})
            if result["status"] == "incomplete":
                raise RuntimeError("Saved incomplete attempt; inspect its provider artifacts before starting any further calls.")
    return prepared


def score(run_path, references, out, tracer_repo=DEFAULT_TRACER_REPO):
    upstream(tracer_repo)
    from tracer.eval.extract import extract_choice
    from tracer.eval.mcq import MCQItem
    from tracer.eval.runners import RunResult
    from tracer.eval.score import score_system
    root, gold = Path(run_path), read(references)
    prepared = read(root / "plan.json")
    if sha256_file(references) != prepared["manifest"]["references_sha256"]:
        raise ValueError("Held-out references changed after the inference manifest was frozen.")
    questions = prepared["manifest"]["questions"]
    if set(gold) != {str(q["id"]) for q in questions} or any(gold[str(q["id"])] not in q["options"] for q in questions):
        raise ValueError("Reference letters must match every frozen question.")
    records, totals, completeness, accounting = {}, {}, {}, {}
    for arm in prepared.get("arms", ARMS):
        rows, outcomes = [], []
        for q in questions:
            correct = gold[str(q["id"])]
            item = MCQItem(q["id"], prepared["patient_id"], q["question"], q["options"], correct, q["options"][correct], len(q["options"]))
            path = root / f"q{q['id']}" / arm / "outcome.json"
            result = read(path) if path.exists() else {"status": "not_run", "answer": ""}
            outcomes.append(result)
            choice = extract_choice(result["answer"], item, allow_llm=False)
            error = result["status"] if result["status"] != "completed" else None
            calls = result.get("agent", {}).get("tool_calls", [])
            n_calls = len(calls) if "agent" in result else (result.get("provider") or {}).get("navigation_calls")
            rows.append(RunResult(arm, item.id, item.patient_id, MODEL, choice.letter, correct,
                not error and choice.letter == correct, result["answer"], choice.method, n_tool_calls=n_calls, tool_calls=calls, error=error))
        records[arm] = [{**asdict(row), "usage": result.get("usage"), "elapsed_seconds": result.get("elapsed_seconds"),
                         "models_served": result.get("models_served"), "accounting_incomplete": result.get("accounting_incomplete")}
                        for row, result in zip(rows, outcomes)]
        keys = set().union(*(r.get("usage") or {} for r in outcomes))
        accounting[arm] = {"usage": {key: sum(values) if all(type(v) is int for v in values) else None
                                      for key in sorted(keys) for values in [[(r.get("usage") or {}).get(key) for r in outcomes]]} if keys else None,
                           "elapsed_seconds": sum(r["elapsed_seconds"] for r in outcomes) if all(r.get("elapsed_seconds") is not None for r in outcomes) else None,
                           "cost_usd": None}
        totals[arm] = asdict(score_system(rows))
        completeness[arm] = {"planned": len(rows), "attempted": sum(r.error != "not_run" for r in rows),
                             "completed": sum(r.error is None for r in rows), "failed": sum(r.error not in {None, "not_run", "incomplete"} for r in rows),
                             "incomplete": sum(r.error == "incomplete" for r in rows),
                             "not_run": sum(r.error == "not_run" for r in rows)}
    fully_attempted = all(c["not_run"] == 0 and c["incomplete"] == 0 for c in completeness.values())
    report = {"manifest_sha256": prepared["manifest_sha256"], "references_sha256": sha256_file(references),
              "status": "completed" if fully_attempted else "incomplete", "completeness": completeness,
              "build_accounting": prepared["build_accounting"], "question_accounting": accounting,
              "extension_accounting": prepared.get("extensions", {}),
              "scoring": "upstream deterministic extraction; attempted failures/unparseable answers count wrong; incomplete plans have no aggregate accuracy",
              "systems": totals if fully_attempted else None, "trials": records}
    save(out, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("plan", "run", "score"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--tracer-repo", type=Path, default=DEFAULT_TRACER_REPO)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--references", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "score":
            if not args.run or not args.references or not args.out:
                parser.error("score requires --run, --references and a new --out file")
            result = score(args.run, args.references, args.out, args.tracer_repo)
        else:
            if not args.manifest or (args.command == "run" and not args.out):
                parser.error("plan/run requires --manifest; run also requires a new --out directory")
            result = run(args.manifest, args.out, args.tracer_repo) if args.command == "run" else plan(args.manifest, args.tracer_repo)
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({"ready": False, "error": str(exc)}))
        raise SystemExit(1) from None
    print(json.dumps({key: result[key] for key in ("ready", "status", "manifest_sha256", "completeness", "systems", "limitations") if key in result}, indent=2))


if __name__ == "__main__":
    main()
