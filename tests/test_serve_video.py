import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from flask import Flask, Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import serve_video
from serve_video import add_run_pages, usage_summary, verify_build, write_metadata


def test_stream_is_preserved_and_saved_with_only_endpoint_fields(tmp_path):
    manifest = {"media_kind": "fictional", "selection": {"duration_seconds": 39, "start_seconds": 180}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    app = Flask(__name__)
    events = [b'data: {"type":"tool_call","name":"query_video_minute"}\n\n',
              b'data: {"type":"reply","text":"<script>unsafe</script>"}\n\n']

    @app.get("/")
    def index():
        return "<html><body>Original viewer</body></html>"

    @app.post("/chat/message")
    def chat():
        return Response(iter(events), mimetype="text/event-stream")

    add_run_pages(app, tmp_path)
    client = app.test_client()
    page = client.get("/").get_data(as_text=True)
    assert "Original viewer" in page and "source second 180" in page
    response = client.post("/chat/message", json={"message": "Inspect this scene", "session_id": "abc",
                                                  "model": "test", "api_key": "must-not-copy"})
    assert response.data == b"".join(events)
    question = next((tmp_path / "chat").glob("*.json"))
    metadata = json.loads(question.read_text())
    assert "api_key" not in metadata
    assert metadata["status"] == "complete" and metadata["terminal_event"] == "reply"
    assert metadata["event_count"] == 2 and metadata["stream_exhausted"] is True
    assert metadata["started_at"] <= metadata["finished_at"]
    assert question.with_suffix(".sse").read_bytes() == b"".join(events)
    details = client.get("/run-details").get_data(as_text=True)
    assert "query_video_minute" in details
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in details
    assert "<script>unsafe</script>" not in details


def stream_app(tmp_path, chunks):
    manifest = {"media_kind": "synthetic", "selection": {"duration_seconds": 39, "start_seconds": 180}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    app = Flask(__name__)

    @app.post("/chat/message")
    def chat():
        return Response(chunks, mimetype="text/event-stream")

    add_run_pages(app, tmp_path)
    return app


def test_disconnect_preserves_partial_events_and_marks_interrupted(tmp_path):
    closed = []
    first = b'data: {"type":"tool_call","name":"query_video_minute"}\n\n'

    def chunks():
        try:
            yield first
            yield b'data: {"type":"reply","text":"not reached"}\n\n'
        finally:
            closed.append(True)

    client = stream_app(tmp_path, chunks()).test_client()
    response = client.post("/chat/message", json={"message": "Inspect"}, buffered=False)
    assert next(response.response) == first
    response.close()
    metadata_path = next((tmp_path / "chat").glob("*.json"))
    metadata = json.loads(metadata_path.read_text())
    assert metadata["status"] == "interrupted" and metadata["terminal_event"] is None
    assert metadata["stream_exhausted"] is False and metadata["event_count"] == 1
    assert metadata_path.with_suffix(".sse").read_bytes() == first
    assert closed == [True]
    details = client.get("/run-details").get_data(as_text=True)
    assert "interrupted" in details and "Synthetic scene demonstration" in details
    assert "not reached" not in details and "and final answer" not in details


@pytest.mark.parametrize(("chunks", "status", "terminal", "count"), [
    ([b'data: {"type":"error","message":"unavailable"}\n\n'], "error", "error", 1),
    ([b'data: {"type":"reply",', b'"text":"ok"}\n', b'\n'], "complete", "reply", 1),
    ([b'data: {"type":"reply","text":"truncated"}'], "interrupted", None, 0),
])
def test_terminal_status_requires_complete_sse_event(tmp_path, chunks, status, terminal, count):
    response = stream_app(tmp_path, iter(chunks)).test_client().post("/chat/message", json={"message": "Inspect"})
    assert response.data == b"".join(chunks)
    metadata = json.loads(next((tmp_path / "chat").glob("*.json")).read_text())
    assert metadata["status"] == status and metadata["terminal_event"] == terminal
    assert metadata["event_count"] == count and metadata["stream_exhausted"] is True


def test_stream_exception_is_preserved_and_saved_as_error(tmp_path):
    def chunks():
        yield b'data: {"type":"tool_call"}\n\n'
        raise RuntimeError("upstream stopped")

    response = stream_app(tmp_path, chunks()).test_client().post("/chat/message", json={"message": "Inspect"})
    with pytest.raises(RuntimeError, match="upstream stopped"):
        _ = response.data
    metadata = json.loads(next((tmp_path / "chat").glob("*.json")).read_text())
    assert metadata["status"] == "error" and metadata["stream_error_type"] == "RuntimeError"
    assert metadata["finished_at"] and metadata["stream_exhausted"] is False


def test_metadata_replace_is_atomic_and_unreadable_legacy_record_does_not_break_page(tmp_path, monkeypatch):
    app = stream_app(tmp_path, iter([]))
    chat = tmp_path / "chat"
    chat.mkdir()
    path = chat / "exchange.json"
    path.write_text('{"status":"in_progress"}')
    original_replace = serve_video.os.replace

    def inspect_replace(source, destination):
        assert json.loads(path.read_text()) == {"status": "in_progress"}
        assert json.loads(Path(source).read_text()) == {"status": "complete"}
        original_replace(source, destination)

    monkeypatch.setattr(serve_video.os, "replace", inspect_replace)
    write_metadata(path, {"status": "complete"})
    assert json.loads(path.read_text()) == {"status": "complete"}
    assert not list(chat.glob(".*"))
    (chat / "old-incomplete.json").write_text('{"status":')
    response = app.test_client().get("/run-details")
    assert response.status_code == 200 and b"Chat metadata unavailable" in response.data


def test_usage_excludes_files_and_does_not_treat_missing_counters_as_zero():
    records = [{"operation": "models.generate_content", "role": "video_tool", "status": "success",
                "usage_metadata": {"prompt_token_count": 100, "candidates_token_count": 20,
                                   "thoughts_token_count": 30, "cached_content_token_count": 10,
                                   "total_token_count": 150}},
               {"operation": "models.generate_content", "role": "video_tool", "status": "error"},
               {"operation": "files.upload", "role": "video_tool", "status": "success"}]
    summary = usage_summary(records)["video_tool"]
    assert summary["calls"] == 2 and summary["errors"] == 1
    assert summary["calls_with_usage"] == 1
    assert summary["total_token_count"] is None
    assert summary["thoughts_token_count"] is None
    assert summary["cached_content_token_count"] is None
    known = usage_summary(records[:1])["video_tool"]
    assert known["total_token_count"] == 150
    assert known["thoughts_token_count"] == 30
    assert known["cached_content_token_count"] == 10
    del records[0]["usage_metadata"]["cached_content_token_count"]
    records[0]["usage_metadata"]["thoughts_token_count"] = 0
    partial = usage_summary(records[:1])["video_tool"]
    assert partial["cached_content_token_count"] is None
    assert partial["thoughts_token_count"] == 0


def completed_store(tmp_path, monkeypatch):
    manifest = {"patient_id": "scene_001", "media_kind": "fictional",
                "selection": {"duration_seconds": 39, "start_seconds": 180}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    result = {"status": "completed", "upstream_commit": "commit-123",
              "prepared_manifest_sha256": serve_video.sha256_file(tmp_path / "manifest.json")}
    (tmp_path / "build-result.json").write_text(json.dumps(result))
    monkeypatch.setattr(serve_video.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout="commit-123\n"))
    return manifest, result


@pytest.mark.parametrize("change", ["status", "manifest", "commit"])
def test_startup_rejects_incomplete_or_stale_build(tmp_path, monkeypatch, change):
    manifest, result = completed_store(tmp_path, monkeypatch)
    if change == "status":
        result["status"] = "running"
    elif change == "manifest":
        manifest["selection"]["start_seconds"] = 0
        (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    else:
        result["upstream_commit"] = "another-commit"
    (tmp_path / "build-result.json").write_text(json.dumps(result))
    with pytest.raises(ValueError):
        verify_build(tmp_path, tmp_path / "tracer")


def test_main_serves_completed_build_with_verified_provenance(tmp_path, monkeypatch):
    completed_store(tmp_path, monkeypatch)
    fake_app = Flask(__name__)
    run_options = {}
    app_options = {}
    monkeypatch.setattr(fake_app, "run", lambda **kwargs: run_options.update(kwargs))

    def create_app(**kwargs):
        app_options.update(kwargs)
        return fake_app

    fake_gemini = ModuleType("tracer.backends.gemini")
    fake_gemini.get_gemini_client = lambda: SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: None))
    fake_gemini.get_files_client = lambda: None
    modules = {name: ModuleType(name) for name in ("tracer", "tracer.backends", "tracer.viewer", "tracer.viewer.app")}
    modules["tracer.backends"].gemini = fake_gemini
    modules["tracer.viewer.app"].create_app = create_app
    modules["tracer.backends.gemini"] = fake_gemini
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(sys, "path", list(sys.path))
    # Keep the test's environment changes scoped despite main() using update().
    monkeypatch.setattr(serve_video.os, "environ", dict(serve_video.os.environ))
    assert serve_video.main(["--store", str(tmp_path), "--tracer-repo", str(tmp_path / "tracer"), "--port", "8123"]) == 0
    assert app_options == {"pat_id": "scene_001", "chat_model": "gemini-4-argon",
                           "chat_models": {"gemini-4-argon": "gemini-4-argon"}}
    assert run_options == {"host": "127.0.0.1", "port": 8123, "debug": False,
                           "use_reloader": False, "threaded": True}
    assert fake_app.test_client().get("/run-details").status_code == 200
