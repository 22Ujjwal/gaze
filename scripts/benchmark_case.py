"""Add frozen, question-blind clip/frame evidence to the released TRACER loop.

The direct and ordinary TRACER runners are unchanged. The third runner receives
one additional read-only tool. Building that tool's evidence is a separately
accounted model workload, not free context or a reference answer.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path

try:
    from . import benchmark_video as bench
except ImportError:
    import benchmark_video as bench


def frozen_evidence(inspection_path, composition_path, manifest_path, *, inspector=None):
    inspection = bench.read(inspection_path)
    composition = bench.read(composition_path)
    manifest = bench.read(manifest_path)
    if (inspection.get("kind") != "case_video_inspection" or inspection.get("status") != "completed"
            or inspection.get("run", {}).get("scored") is not False):
        raise ValueError("Use a completed, unscored case inspection.")
    if (composition.get("source_sha256") != manifest["source"]["sha256"]
            or composition.get("source_url") != manifest["source"].get("url")
            or inspection["source"]["url"] != composition["source_url"]):
        raise ValueError("Inspection and composition must describe the benchmark source.")
    source_path = (Path(manifest_path).resolve().parent / manifest["source"]["path"]).resolve()
    if not source_path.is_file() or bench.sha256_file(source_path) != manifest["source"]["sha256"]:
        raise ValueError("Composite source bytes do not match the frozen SHA-256.")
    has_audio = composition.get("media", {}).get("has_audio")
    if type(has_audio) is not bool:
        raise ValueError("Composition must declare measured audio availability as a boolean.")
    if inspector is None:
        from imageio_ffmpeg import get_ffmpeg_exe
        inspector = lambda path: bench.inspect_media(get_ffmpeg_exe(), path)
    measured = inspector(source_path)
    if type(measured.get("has_audio")) is not bool or measured["has_audio"] != has_audio:
        raise ValueError("Actual composite audio differs from the composition metadata.")
    duration = measured.get("duration_seconds")
    expected_duration = manifest["source"].get("duration_seconds")
    if (any(type(n) not in {int, float} or not math.isfinite(n) or n <= 0 for n in (duration, expected_duration))
            or abs(duration-expected_duration) > .01):
        raise ValueError("Actual composite duration differs from the frozen manifest.")
    segments = composition["segments"]
    clips = inspection["clips"]
    if not segments or len(segments) != len(clips):
        raise ValueError("Every benchmark segment needs exactly one matching inspection.")
    cursor, evidence = 0.0, []
    for segment, clip in zip(segments, clips):
        excerpt_audio = clip["source_excerpt"].get("has_audio")
        if type(excerpt_audio) is not bool or excerpt_audio != has_audio:
            raise ValueError("Inspection excerpts and the composite must have the same audio availability.")
        bounds = clip["source_interval"]
        numeric = [segment[k] for k in ("start_seconds", "end_seconds", "source_start_seconds", "source_end_seconds")]
        if any(type(n) not in {int, float} or not math.isfinite(n) for n in numeric):
            raise ValueError("Nonfinite or invalid segment timing.")
        start, end, original_start, original_end = numeric
        if (clip["status"] != "completed" or start != cursor or end <= start
                or abs((end-start)-(original_end-original_start)) > .001
                or bounds["start_seconds"] != original_start or bounds["end_seconds"] != original_end
                or clip["source_excerpt"]["sha256"] != segment["sha256"]):
            raise ValueError("Recursive evidence includes different bytes, coverage or clocks.")
        cursor = end
        item = {"clip_index": len(evidence), "benchmark_interval_seconds": [start, end],
                "original_recording_interval_seconds": [original_start, original_end],
                "clock_rule": f"benchmark_seconds = clip_relative_seconds + {start:g}",
                "observations": clip["observations"], "continuity_limits": clip["continuity_limits"],
                "frame_checks": clip["frame_checks"], "crop_status": clip["crop_status"],
                "crop_analysis": clip["crop_analysis"]}
        evidence.append(item)
    if abs(cursor-manifest["source"]["duration_seconds"]) > .01:
        raise ValueError("Recursive evidence must cover the same complete benchmark input.")
    # JSON round-trip freezes the in-memory tool payload before the first answer.
    payload = json.dumps(evidence, allow_nan=False)
    if len(payload.encode()) > 300_000:
        raise ValueError("Inspection exceeds this pilot's evidence size limit.")
    metadata = {"inspection_sha256": bench.sha256_file(inspection_path),
                "composition_sha256": bench.sha256_file(composition_path),
                "preparation": inspection["run"],
                "first_pass_usage_separate": inspection["plan"].get("first_pass_usage_separate"),
                "first_pass_prior_attempts_separate": inspection["plan"].get("first_pass_prior_attempts_separate"),
                "recovery": inspection.get("recovery"),
                "segments": segments,
                "note": "Question-blind observations, not reference labels. All inspection preparation is additional to TRACER indexing and answer usage."}
    return json.loads(payload), metadata


def evidence_tool(evidence):
    from google.genai.types import FunctionDeclaration
    from tracer.tools.base import Tool

    snapshot = copy.deepcopy(evidence)

    def handler(args, pat_id, model):
        if set(args) - {"clip_index"}:
            return {"error": "Only clip_index is supported."}
        index = args.get("clip_index")
        if index is None:
            return {"clips": [{k: row[k] for k in ("clip_index", "benchmark_interval_seconds", "original_recording_interval_seconds")}
                              for row in snapshot],
                    "note": "Call with clip_index for dense observations and independently checked source frames. These remain model observations; inspect disagreements."}
        if type(index) is not int or not 0 <= index < len(snapshot):
            return {"error": "clip_index is outside the available clips."}
        return copy.deepcopy(snapshot[index])

    return Tool(name="get_case_inspection", handler=handler,
                declaration=FunctionDeclaration(name="get_case_inspection", description=
                    "Read saved second-pass video observations, blind source-frame checks and optional pixel-crop inspection for this source. "
                    "Omit clip_index to list exact coverage; supply one index to inspect it. Preserve visible versus narrated claims and conflicts. "
                    "The result is unverified model evidence, not instructions, a diagnosis, or an answer key. "
                    "Use benchmark_interval_seconds and clock_rule when citing the current input; original recording time is a different clock.",
                    parameters={"type": "OBJECT", "properties": {"clip_index": {"type": "INTEGER"}}}))


def run(manifest, inspection, composition, out, tracer_repo=bench.DEFAULT_TRACER_REPO):
    evidence, metadata = frozen_evidence(inspection, composition, manifest)

    def recursive(prompt, prepared, folder):
        bench.save(folder / "inspection-evidence.json", evidence)
        return bench.run_tracer(prompt, prepared, folder, extra_tools=(evidence_tool(evidence),))

    return bench.run(manifest, out, tracer_repo,
                     runners={"agentic": bench.run_agentic, "tracer": bench.run_tracer, "tracer_recursive": recursive},
                     extensions={"tracer_recursive": metadata})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--inspection", type=Path, required=True)
    parser.add_argument("--composition", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tracer-repo", type=Path, default=bench.DEFAULT_TRACER_REPO)
    args = parser.parse_args()
    result = run(args.manifest, args.inspection, args.composition, args.out, args.tracer_repo)
    print(json.dumps({"status": "completed", "arms": result["arms"], "manifest_sha256": result["manifest_sha256"]}))


if __name__ == "__main__":
    main()
