"""Offline paired-run checks; all model and media operations are injected."""
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts import benchmark_video as bench

sys.path.insert(0, str(bench.DEFAULT_TRACER_REPO))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    from tracer.tools import video
    monkeypatch.setattr(video, "VIDEO_TOOL_MODEL", bench.MODEL)
    source = tmp_path / "source.mp4"
    source.write_bytes(b"synthetic fixture, no real video")
    store = tmp_path / "store"
    clip = store / "video/2000_01_01/00_00_r001_lt.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"synthetic clip")
    prepared = {"clinical_data_supplied": False, "media_kind": "synthetic", "patient_id": "scene_001",
        "source": {"sha256": bench.sha256_file(source), "url": None},
        "selection": {"start_seconds": 0, "end_seconds": 10, "duration_seconds": 10},
        "encoding": {"height": 540}, "clips": [{"video_id": str(clip.relative_to(store / "video")),
        "sha256": bench.sha256_file(clip), "synthetic_minute_utc": "2000-01-01T00:00:00Z",
        "source_start_seconds": 0, "source_end_seconds": 10, "duration_seconds": 10, "has_audio": True}]}
    write(store / "manifest.json", prepared)
    write(store / "build-result.json", {"status": "completed", "model_requested": bench.MODEL,
        "upstream_commit": bench.UPSTREAM, "prepared_manifest_sha256": bench.sha256_file(store / "manifest.json")})
    write(store / "model-calls.jsonl", {"operation": "models.generate_content", "model_served": bench.MODEL,
        "usage_metadata": {"prompt_token_count": 8, "candidates_token_count": 2, "total_token_count": 10}})
    for folder in ("perception", "reports", "timelines"):
        write(store / folder / "fixture.json", {"synthetic": True})
    report = store / "reports/scene_001/hour_2000-01-01_00.md"
    report.parent.mkdir(parents=True)
    report.write_text("Saved report: the source shows red before blue.")
    (store / "stays.csv").write_text("pat_id,start_time_utc,end_time_utc,room,video_dir,timeline_dir\nscene_001,2000-01-01T00:00:00Z,2000-01-01T00:00:00Z,r001,,\n")
    write(store / "timelines/scene_001_timeline.json", {"pat_id": "scene_001", "n_hours": 1, "n_minutes": 1, "demographics": {}, "encounters": []})
    refs = tmp_path / "references.json"
    write(refs, {"0": "A", "1": "A"})
    manifest = {"schema_version": 1, "references_sha256": bench.sha256_file(refs), "source": {"path": "source.mp4", "sha256": bench.sha256_file(source),
        "duration_seconds": 10, "media_kind": "synthetic"}, "tracer_store": {"path": "store", "sha256": bench.store_fingerprint(store)},
        "questions": [{"id": 0, "question": "Which step comes first?", "options": {"A": "Blue screen", "B": "Red screen"}},
                      {"id": 1, "question": "Which step comes second?", "options": {"A": "Blue screen", "B": "Red screen"}}]}
    path = tmp_path / "manifest.json"
    write(path, manifest)
    with patch.object(bench, "upstream", return_value=bench.UPSTREAM):
        yield SimpleNamespace(root=tmp_path, path=path, manifest=manifest, prepared=prepared, store=store, source=source, refs=refs)


def inspector(_):
    return {"duration_seconds": 10, "has_audio": True}


def refreeze(f):
    write(f.store / "manifest.json", f.prepared)
    build = bench.read(f.store / "build-result.json")
    build["prepared_manifest_sha256"] = bench.sha256_file(f.store / "manifest.json")
    write(f.store / "build-result.json", build)
    f.manifest["tracer_store"]["sha256"] = bench.store_fingerprint(f.store)
    write(f.path, f.manifest)


def test_preflight_is_offline_and_keeps_build_usage_separate(fixture):
    with patch.object(bench.agentic_video, "create_client", side_effect=AssertionError("No provider call")):
        plan = bench.plan(fixture.path, inspector=inspector)
    assert plan["ready"] and plan["has_audio"] and plan["tracer_clips_have_audio"]
    assert plan["build_accounting"]["usage"]["total_token_count"] == 10
    assert plan["build_accounting"]["usage"]["thoughts_token_count"] is None
    assert plan["build_accounting"]["cost_usd"] is None


@pytest.mark.parametrize("kind", ["general", "patient", "unknown"])
def test_unsupported_source_kinds_are_not_silently_relabelled(fixture, kind):
    fixture.manifest["source"]["media_kind"] = kind
    write(fixture.path, fixture.manifest)
    with pytest.raises(ValueError, match="Blocked"):
        bench.plan(fixture.path, inspector=inspector)


def test_published_source_requires_matching_provenance(fixture):
    fixture.manifest["source"].update(media_kind="published", url="https://example.com/permitted-source")
    fixture.prepared.update(media_kind="published")
    fixture.prepared["source"]["url"] = fixture.manifest["source"]["url"]
    refreeze(fixture)
    assert bench.plan(fixture.path, inspector=inspector)["ready"]
    fixture.manifest["source"]["url"] = "https://example.com/different"
    write(fixture.path, fixture.manifest)
    with pytest.raises(ValueError, match="does not match"):
        bench.plan(fixture.path, inspector=inspector)


@pytest.mark.parametrize("change", ["source", "store", "clip", "audio", "interval", "offset", "nonfinite", "gold"])
def test_frozen_inputs_fail_closed(fixture, change):
    if change == "source":
        fixture.source.write_bytes(b"replaced")
    elif change == "store":
        write(fixture.store / "reports/fixture.json", {"changed": True})
    elif change == "clip":
        (fixture.store / "video" / fixture.prepared["clips"][0]["video_id"]).write_bytes(b"changed")
    elif change in {"audio", "interval", "offset", "nonfinite"}:
        clip = fixture.prepared["clips"][0]
        if change == "audio":
            clip["has_audio"] = False
        if change == "interval":
            clip["source_end_seconds"] = 9
        if change == "offset":
            clip["source_start_seconds"] = 1
        if change == "nonfinite":
            clip["source_end_seconds"] = float("nan")
        refreeze(fixture)
    else:
        fixture.manifest["questions"][0]["correct_letter"] = "A"
        write(fixture.path, fixture.manifest)
    with pytest.raises(ValueError):
        bench.plan(fixture.path, inspector=inspector)


def test_both_arms_receive_identical_questions_without_loading_references(fixture):
    calls = []

    def runner(prompt, prepared, folder):
        calls.append((folder.parent.name, folder.name, prompt))
        assert "correct_letter" not in prompt and "gold_answer" not in prompt
        return {"answer": "Answer: A", "status": "completed", "usage": None}

    output = fixture.root / "run"
    bench.run(fixture.path, output, runners=dict.fromkeys(bench.ARMS, runner), inspector=inspector)
    assert len(calls) == 4
    assert calls[0][2] == calls[1][2] and calls[2][2] == calls[3][2]
    for q in fixture.manifest["questions"]:
        for arm in bench.ARMS:
            result = bench.read(output / f"q{q['id']}" / arm / "outcome.json")
            assert result["usage"] is None and result["elapsed_seconds"] >= 0
    with pytest.raises(ValueError, match="resume"):
        bench.run(fixture.path, output, runners=dict.fromkeys(bench.ARMS, runner), inspector=inspector)
    assert len(calls) == 4


def test_declared_extension_arm_is_scored_without_changing_default_arms(fixture):
    def runner(prompt, prepared, folder):
        return {"answer": "Answer: A", "status": "completed", "usage": None}

    out = fixture.root / "extended"
    extension = {"tracer_recursive": {"inspection_sha256": "frozen",
                 "preparation": {"reported_tokens": 42, "usage_complete": False},
                 "first_pass_usage_separate": {"total_tokens": 100},
                 "first_pass_prior_attempts_separate": [{"usage": None}]}}
    prepared = bench.run(fixture.path, out, runners={name: runner for name in (*bench.ARMS, "tracer_recursive")},
                         inspector=inspector, extensions=extension)
    assert prepared["arms"] == ["agentic", "tracer", "tracer_recursive"]
    report = bench.score(out, fixture.refs, fixture.root / "score.json")
    assert set(report["trials"]) == set(prepared["arms"])
    assert report["completeness"]["tracer_recursive"]["completed"] == 2
    assert report["extension_accounting"] == extension
    assert bench.read(fixture.root / "score.json")["extension_accounting"] == extension
    assert report["question_accounting"]["tracer_recursive"]["usage"] is None
    assert bench.ARMS == ("agentic", "tracer")


def test_uncertain_failure_is_saved_without_retry_or_further_calls(fixture):
    calls = []

    def failure(prompt, prepared, folder):
        calls.append(True)
        write(folder / "provider/result.json", {"status": "failed", "usage": {"total_tokens": 14}})
        raise TimeoutError("sensitive provider detail")

    output = fixture.root / "failed"
    with pytest.raises(TimeoutError):
        bench.run(fixture.path, output, runners=dict.fromkeys(bench.ARMS, failure), inspector=inspector)
    saved = bench.read(output / "q0/agentic/outcome.json")
    assert saved["status"] == "failed" and saved["error_class"] == "TimeoutError"
    assert "sensitive" not in json.dumps(saved) and calls == [True]
    assert saved["usage"]["total_tokens"] == 14 and "provider/result.json" in saved["artifacts"]


def test_separate_upstream_scoring_counts_unknown_and_failed_answers_wrong(fixture):
    output = fixture.root / "scoring"

    def runner(prompt, prepared, folder):
        if folder.name == "tracer":
            return {"answer": "Not enough evidence.", "status": "completed", "usage": {"total_token_count": 10}}
        return {"answer": "Answer: A", "status": "completed" if folder.parent.name == "q0" else "failed",
                "usage": {"total_tokens": 5} if folder.parent.name == "q0" else None}

    bench.run(fixture.path, output, runners=dict.fromkeys(bench.ARMS, runner), inspector=inspector)
    refs = fixture.root / "references.json"
    write(refs, {"0": "A", "1": "A"})
    report = bench.score(output, refs, fixture.root / "scores.json")
    assert report["systems"]["agentic"]["accuracy"] == .5
    assert report["systems"]["agentic"]["n_error"] == 1
    assert report["systems"]["tracer"]["n_unparseable"] == 2
    assert report["systems"]["tracer"]["n_correct"] == 0
    assert report["status"] == "completed"
    assert report["completeness"]["agentic"] == {"planned": 2, "attempted": 2, "completed": 1, "failed": 1, "incomplete": 0, "not_run": 0}
    assert report["question_accounting"]["agentic"]["usage"]["total_tokens"] is None
    assert report["question_accounting"]["tracer"]["usage"]["total_token_count"] == 20
    assert report["build_accounting"]["usage"]["total_token_count"] == 10
    with pytest.raises(FileExistsError):
        bench.score(output, refs, fixture.root / "scores.json")


@pytest.mark.parametrize("timeout", [False, True])
def test_actual_upstream_loop_calls_video_tool_and_records_nested_usage(fixture, monkeypatch, timeout):
    from google.genai import types
    from tracer import config
    from tracer.backends import gemini
    from tracer.harness import prompt_cache
    from tracer.tools import video
    from tracer.harness.configs import resolve

    def response(part):
        return types.GenerateContentResponse(model_version=bench.MODEL,
            usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=4, candidates_token_count=2, total_token_count=6),
            candidates=[types.Candidate(content=types.Content(role="model", parts=[part]))])

    replies = iter([response(types.Part(function_call=types.FunctionCall(name="list_hourly_reports", args={}))),
        response(types.Part(function_call=types.FunctionCall(name="get_hourly_report", args={"date": "2000-01-01", "hour": 0}))),
        response(types.Part(function_call=types.FunctionCall(name="query_video_minute",
        args={"minute_pt": "2000-01-01 00:00", "prompt": "Which color appears first?"}))), response(types.Part(text="Answer: B"))])

    def generate(**kwargs):
        assert kwargs["model"] == bench.MODEL
        assert len(kwargs["config"].tools[0].function_declarations) == len(resolve("reports_video")) == 9
        return next(replies)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate))
    def video_generate(**kwargs):
        if timeout:
            raise TimeoutError("Unconfirmed video request")
        return response(types.Part(text="Red screen at 00:00–00:02."))

    video_client = SimpleNamespace(models=SimpleNamespace(generate_content=video_generate),
        files=SimpleNamespace(upload=lambda **kw: types.File(name="files/fixture", uri="https://example.com/offline.mp4", mime_type="video/mp4", state="ACTIVE"), delete=lambda **kw: None))
    monkeypatch.setattr(gemini, "get_gemini_client", lambda: client)
    factory = lambda: video_client
    monkeypatch.setattr(gemini, "get_files_client", factory)
    monkeypatch.setattr(video, "VIDEO_TOOL_MODEL", bench.MODEL)
    cache = prompt_cache.get_or_create

    plan = bench.plan(fixture.path, inspector=inspector)
    folder = fixture.root / "trial"
    folder.mkdir()
    outcome = bench.run_tracer("Frozen question", plan, folder)
    assert outcome["status"] == ("incomplete" if timeout else "completed") and outcome["answer"] == "Answer: B"
    assert outcome["accounting_incomplete"] is timeout
    assert outcome["model_calls"] == 5 and outcome["usage"]["total_token_count"] == (None if timeout else 30)
    assert outcome["usage"]["thoughts_token_count"] is None
    assert config.data_root() == fixture.store
    calls = outcome["agent"]["tool_calls"]
    assert calls[0]["response"]["reports"] == [{"date": "2000-01-01", "hour": 0}]
    assert calls[1]["response"]["markdown"].endswith("Saved report: the source shows red before blue.")
    assert "OUTSIDE" not in calls[1]["response"]["markdown"]
    assert outcome["report_tool_adapter"] == plan["report_tool_adapter"]
    left = calls[2]["response"]["left_view"]
    assert "TimeoutError" in left["error"] if timeout else left["answer"] == "Red screen at 00:00–00:02."
    assert "no clip" in calls[2]["response"]["right_view"]["error"]
    assert [r["operation"] for r in outcome["files_operations"]] == ["files.upload", "files.delete"]
    assert outcome["files_operations"][0]["request"]["kwargs"]["file"]["sha256"] == fixture.prepared["clips"][0]["sha256"]
    assert client.models.generate_content is generate
    assert gemini.get_files_client is factory and prompt_cache.get_or_create is cache


def test_missing_hour_report_blocks_before_either_paid_arm(fixture):
    (fixture.store / "reports/scene_001/hour_2000-01-01_00.md").unlink()
    refreeze(fixture)
    def must_not_call(*args):
        pytest.fail("Missing report must be discovered before a provider call")
    with pytest.raises(ValueError, match="reports are not discoverable"):
        bench.run(fixture.path, fixture.root / "missing-report", runners=dict.fromkeys(bench.ARMS, must_not_call), inspector=inspector)
    assert not (fixture.root / "missing-report").exists()


@pytest.mark.parametrize("problem", ["path_override", "imported_settings"])
def test_invalid_tracer_configuration_blocks_before_either_paid_arm(fixture, monkeypatch, problem):
    from tracer.tools import video
    if problem == "path_override":
        stays = fixture.store / "stays.csv"
        stays.write_text(stays.read_text().replace("r001,,", "r001,/outside/video,"))
        refreeze(fixture)
    else:
        monkeypatch.setattr(video, "DEFAULT_FPS", 2)
    def must_not_call(*args):
        pytest.fail("Invalid preflight must not call either arm")
    with pytest.raises(ValueError, match="paths|settings"):
        bench.run(fixture.path, fixture.root / "blocked", runners=dict.fromkeys(bench.ARMS, must_not_call), inspector=inspector)
    assert not (fixture.root / "blocked").exists()


def test_uncertain_accounting_stops_before_further_trials(fixture):
    calls = []
    def runner(*args):
        calls.append(True)
        return {"status": "incomplete", "answer": "Answer: A", "usage": None}
    with pytest.raises(RuntimeError, match="incomplete attempt"):
        bench.run(fixture.path, fixture.root / "timeout", runners=dict.fromkeys(bench.ARMS, runner), inspector=inspector)
    assert calls == [True]
    assert bench.read(fixture.root / "timeout/q0/agentic/outcome.json")["status"] == "incomplete"


def test_incomplete_plan_has_coverage_but_no_aggregate_accuracy(fixture):
    root = fixture.root / "partial"
    root.mkdir()
    write(root / "plan.json", bench.plan(fixture.path, inspector=inspector))
    write(root / "q0/agentic/outcome.json", {"answer": "Answer: A", "status": "failed"})
    report = bench.score(root, fixture.refs, fixture.root / "partial-score.json")
    assert report["status"] == "incomplete" and report["systems"] is None
    assert report["completeness"]["agentic"] == {"planned": 2, "attempted": 1, "completed": 0, "failed": 1, "incomplete": 0, "not_run": 1}
    assert report["completeness"]["tracer"]["not_run"] == 2


def test_mutated_references_are_rejected_before_scoring(fixture):
    root = fixture.root / "wrong-gold"
    root.mkdir()
    write(root / "plan.json", bench.plan(fixture.path, inspector=inspector))
    write(fixture.refs, {"0": "B", "1": "A"})
    with pytest.raises(ValueError, match="references changed"):
        bench.score(root, fixture.refs, fixture.root / "score.json")


def test_final_trial_incomplete_suppresses_aggregate_scores(fixture):
    root = fixture.root / "final-incomplete"
    def runner(prompt, prepared, folder):
        status = "incomplete" if folder.parent.name == "q1" and folder.name == "tracer" else "completed"
        return {"status": status, "answer": "Answer: A", "usage": None}
    with pytest.raises(RuntimeError):
        bench.run(fixture.path, root, runners=dict.fromkeys(bench.ARMS, runner), inspector=inspector)
    report = bench.score(root, fixture.refs, fixture.root / "incomplete-scores.json")
    assert report["status"] == "incomplete" and report["systems"] is None
    assert report["completeness"]["tracer"]["not_run"] == 0
    assert report["completeness"]["tracer"]["incomplete"] == 1


@pytest.mark.parametrize("problem", ["recording_errors", "interaction_recording_errors"])
def test_direct_arm_recording_failure_is_not_a_success(fixture, monkeypatch, problem):
    def fake(video, out, **kwargs):
        out.mkdir()
        (out / "analysis.md").write_text("Answer: A")
        return {"status": "completed", "usage": {"total_tokens": 5}, "model_returned": bench.MODEL, problem: 1}
    monkeypatch.setattr(bench.agentic_video, "analyze_agentic_video", fake)
    folder = fixture.root / problem
    folder.mkdir()
    outcome = bench.run_agentic("Question", bench.plan(fixture.path, inspector=inspector), folder)
    assert outcome["status"] == "failed" and outcome["answer"] == "Answer: A" and outcome["usage"]["total_tokens"] == 5


def test_cli_missing_source_reports_blocker_without_provider_call(fixture):
    fixture.source.unlink()
    result = subprocess.run([sys.executable, bench.__file__, "plan", "--manifest", str(fixture.path)], capture_output=True, text=True)
    assert result.returncode == 1 and not result.stderr
    assert json.loads(result.stdout)["ready"] is False
    assert "Source bytes" in json.loads(result.stdout)["error"]
