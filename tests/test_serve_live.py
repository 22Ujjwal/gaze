import io
import json
from pathlib import Path
import subprocess
import sys
import threading
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import serve_live


ORIGIN = {"Origin": "http://localhost"}


def upload(client, *, body=b"video-content", filename="clip.mp4", request_id=None,
           question="What happens?", media_kind="general", headers=None):
    return client.post("/api/jobs", data={
        "file": (io.BytesIO(body), filename), "request_id": request_id or uuid.uuid4().hex,
        "question": question, "media_kind": media_kind,
    }, headers=ORIGIN if headers is None else headers)


def fake_runner(video, out, *, media_kind, question, on_progress):
    assert video.is_file()
    for stage in ("validating", "uploading", "processing", "counting", "generating", "cleanup"):
        on_progress(stage)
    out.mkdir()
    result = {"status": "completed", "model_served": "gemini-test",
              "usage_metadata": None, "recording_errors": 0,
              "question": question, "file_cleanup": {"api_accepted": True}}
    (out / "result.json").write_text(json.dumps(result))
    (out / "analysis.md").write_text("00:02 — A person opens the door. <script>not HTML</script>")
    return result


@pytest.fixture
def app(tmp_path):
    application = serve_live.create_app(tmp_path / "jobs", runner=fake_runner,
                                       inspector=lambda *_: {"duration_seconds": 12}, start_worker=False)
    application.config["TESTING"] = True
    yield application
    application.extensions["argon_jobs"].close()


def test_upload_run_result_and_range_playback(app):
    client = app.test_client()
    response = upload(client)
    assert response.status_code == 202
    job = response.json
    assert job["status"] == "queued"
    assert client.get(job["result_url"]).status_code == 202
    assert app.extensions["argon_jobs"].run_next()
    status = client.get(job["status_url"]).json
    assert status["status"] == "completed" and status["has_result"]
    assert status["started_at"] <= status["finished_at"]
    result = client.get(job["result_url"])
    assert result.mimetype == "application/json"
    assert result.json["result"]["usage_metadata"] is None
    assert result.json["analysis"].endswith("<script>not HTML</script>")
    assert "no-store" in result.headers["Cache-Control"]
    media = client.get(job["media_url"], headers={"Range": "bytes=0-4"})
    assert media.status_code == 206 and media.data == b"video"


def test_idempotent_retry_and_conflicting_inputs(app):
    client, request_id = app.test_client(), uuid.uuid4().hex
    first = upload(client, request_id=request_id)
    second = upload(client, request_id=request_id)
    assert second.status_code == 200 and second.json["reused"]
    assert first.json["job_id"] == second.json["job_id"]
    changed = upload(client, request_id=request_id, question="A different question")
    assert changed.status_code == 409
    store = app.extensions["argon_jobs"]
    assert len(list(store.jobs_dir.iterdir())) == 1
    assert list(store.uploads_dir.iterdir()) == []


def test_queue_bound_and_capacity_after_completion(app):
    client = app.test_client()
    assert upload(client).status_code == 202
    assert upload(client).status_code == 202
    assert upload(client).status_code == 429
    assert app.extensions["argon_jobs"].run_next()
    assert upload(client).status_code == 202


def test_one_active_worker_and_two_waiting_jobs(tmp_path):
    started, release = threading.Event(), threading.Event()
    calls = []
    def blocked(*args, **kwargs):
        calls.append(args[0])
        started.set()
        assert release.wait(3)
        return fake_runner(*args, **kwargs)
    app = serve_live.create_app(tmp_path, runner=blocked,
                               inspector=lambda *_: {"duration_seconds": 1}, start_worker=False)
    client, store = app.test_client(), app.extensions["argon_jobs"]
    upload(client)
    worker = threading.Thread(target=store.run_next)
    worker.start()
    assert started.wait(3)
    try:
        assert store.run_next() is False
        assert upload(client).status_code == 202
        assert upload(client).status_code == 202
        assert upload(client).status_code == 429
    finally:
        release.set()
        worker.join(3)
        store.close()
    assert len(calls) == 1


@pytest.mark.parametrize("headers", [
    {"Origin": "https://attacker.example"},
    {"Origin": "null"},
    {"Origin": "http://localhost", "Sec-Fetch-Site": "cross-site"},
    {"Origin": "http://localhost", "Referer": "https://attacker.example/form"},
    {},
])
def test_cross_origin_posts_are_rejected(app, headers):
    response = upload(app.test_client(), headers=headers)
    assert response.status_code == 403
    assert list(app.extensions["argon_jobs"].jobs_dir.iterdir()) == []


def test_dns_rebinding_and_asset_traversal_are_rejected(app):
    client = app.test_client()
    assert client.get("/api/config", base_url="http://attacker.example").status_code == 403
    assert client.get("/api/config", headers={"Origin": "https://attacker.example"}).status_code == 403
    assert client.get("/live/assets/serve_live.py").status_code == 404
    assert client.get("/api/jobs/not-a-job/media").status_code == 404
    assert client.get("/api/jobs/../jobs.sqlite").status_code == 404


def test_actual_live_frontend_and_assets_are_served(app):
    client = app.test_client()
    assert client.get("/").location == "/live/"
    page = client.get("/live/")
    assert page.status_code == 200 and page.mimetype == "text/html"
    for filename in ("styles.css", "app.js", "state.mjs", "mark.svg", "marked.esm.js", "purify.es.mjs"):
        response = client.get(f"/live/assets/{filename}")
        assert response.status_code == 200, filename
        assert response.data == (serve_live.LIVE_ROOT / "assets" / filename).read_bytes()
    assert client.get("/live/assets/../index.html").status_code == 404


def test_filename_is_never_used_as_storage_path(app):
    response = upload(app.test_client(), filename="../../outside.mp4")
    assert response.status_code == 202
    store = app.extensions["argon_jobs"]
    stored = store.jobs_dir / response.json["job_id"]
    assert [path.name for path in stored.iterdir()] == ["source.mp4"]
    assert not (store.root.parent / "outside.mp4").exists()
    assert "outside" not in json.dumps(response.json)


def test_byte_limit_and_empty_upload_before_worker(app, monkeypatch):
    monkeypatch.setattr(serve_live, "MAX_FILE_BYTES", 8)
    client = app.test_client()
    assert upload(client, body=b"x" * 9).status_code == 413
    assert upload(client, body=b"").status_code == 400
    store = app.extensions["argon_jobs"]
    assert list(store.jobs_dir.iterdir()) == []
    assert list(store.uploads_dir.iterdir()) == []


def test_recording_larger_than_multipart_read_buffer_is_accepted(app):
    # Werkzeug reads multipart data in 64 KiB chunks. Real video uploads cross
    # those boundaries; a tiny fixture cannot expose its decoder buffer limit.
    body = b"video\r\n" * (2 * 1024 * 1024)
    response = upload(app.test_client(), body=body)
    assert response.status_code == 202
    store = app.extensions["argon_jobs"]
    assert (store.jobs_dir / response.json["job_id"] / "source.mp4").stat().st_size == len(body)


def test_oversized_form_field_is_rejected(app):
    response = upload(app.test_client(), question="x" * (1024 * 1024))
    assert response.status_code == 413
    assert "form" in response.json["error"]["message"].lower()
    assert list(app.extensions["argon_jobs"].jobs_dir.iterdir()) == []


@pytest.mark.parametrize("duration", [601, 0, float("nan"), float("inf")])
def test_duration_limit_before_model_call(tmp_path, duration):
    calls = []
    app = serve_live.create_app(tmp_path, runner=lambda *a, **k: calls.append(a),
                               inspector=lambda *_: {"duration_seconds": duration}, start_worker=False)
    assert upload(app.test_client()).status_code == 400
    assert calls == [] and not app.extensions["argon_jobs"].run_next()


def test_invalid_media_and_timeout_return_safe_error(tmp_path):
    def inspector(*_):
        raise subprocess.TimeoutExpired(["ffmpeg", "/private/secret/path"], 30)
    app = serve_live.create_app(tmp_path, inspector=inspector, start_worker=False)
    response = upload(app.test_client())
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_media"
    assert "/private" not in response.text


def test_input_validation(app):
    client = app.test_client()
    for kwargs in ({"filename": "recording.txt"}, {"request_id": "../bad"},
                   {"question": "x" * 2001}, {"media_kind": "private-patient"}):
        assert upload(client, **kwargs).status_code == 400
    assert list(app.extensions["argon_jobs"].jobs_dir.iterdir()) == []


def test_worker_failure_preserves_result_without_exposing_provider_error(tmp_path):
    def failing(video, out, **kwargs):
        out.mkdir()
        result = {"status": "failed", "error": {"class": "ValueError", "status": 400,
                  "message": "secret key at /private/path"},
                  "file_cleanup": {"error": {"class": "DeleteError", "message": "secret key"}}}
        (out / "result.json").write_text(json.dumps(result))
        raise ValueError("secret key at /private/path")
    app = serve_live.create_app(tmp_path, runner=failing,
                               inspector=lambda *_: {"duration_seconds": 2}, start_worker=False)
    client = app.test_client()
    job = upload(client).json
    app.extensions["argon_jobs"].run_next()
    assert client.get(job["status_url"]).json["status"] == "failed"
    result = client.get(job["result_url"])
    assert result.json["result"]["error"] == {"class": "ValueError", "status": 400}
    assert "secret key" not in result.text and "/private/path" not in result.text
    assert client.get(job["media_url"]).status_code == 200


def test_restart_marks_pending_and_running_interrupted_without_retry(app):
    client, store = app.test_client(), app.extensions["argon_jobs"]
    first, second = upload(client).json, upload(client).json
    with store.connection() as db:
        db.execute("UPDATE jobs SET status='running' WHERE id=?", (first["job_id"],))
    store.close()
    calls = []
    reopened = serve_live.JobStore(store.root, runner=lambda *a, **k: calls.append(a), start_worker=False)
    for job in (first, second):
        assert reopened.get(job["job_id"])["status"] == "interrupted"
    assert reopened.run_next() is False and calls == []
    reopened.close()


def test_second_owner_is_rejected_without_changing_active_jobs(app):
    client, store = app.test_client(), app.extensions["argon_jobs"]
    first, second = upload(client).json, upload(client).json
    with store.connection() as db:
        db.execute("UPDATE jobs SET status='running', stage='generating' WHERE id=?", (first["job_id"],))
    before = [store.get(job["job_id"]) for job in (first, second)]
    with pytest.raises(RuntimeError, match="already belongs"):
        serve_live.JobStore(store.root, start_worker=False)
    assert [store.get(job["job_id"]) for job in (first, second)] == before


def test_close_holds_ownership_until_slow_worker_exits(tmp_path):
    started, release = threading.Event(), threading.Event()
    def blocked(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return fake_runner(*args, **kwargs)
    app = serve_live.create_app(tmp_path, runner=blocked,
                               inspector=lambda *_: {"duration_seconds": 1})
    store = app.extensions["argon_jobs"]
    job = upload(app.test_client()).json
    assert started.wait(3)
    try:
        store.close()
        assert store.thread.is_alive()
        with pytest.raises(RuntimeError, match="already belongs"):
            serve_live.JobStore(tmp_path, start_worker=False)
        assert store.get(job["job_id"])["status"] == "running"
    finally:
        release.set()
        store.thread.join(3)
        store.close()
    reopened = serve_live.JobStore(tmp_path, start_worker=False)
    assert reopened.get(job["job_id"])["status"] == "completed"
    reopened.close()


def test_incomplete_output_is_not_reported_complete(tmp_path):
    def incomplete(*args, **kwargs):
        result = fake_runner(*args, **kwargs)
        result["status"] = "incomplete"
        (args[1] / "result.json").write_text(json.dumps(result))
        return result
    app = serve_live.create_app(tmp_path, runner=incomplete,
                               inspector=lambda *_: {"duration_seconds": 2}, start_worker=False)
    client = app.test_client()
    job = upload(client).json
    app.extensions["argon_jobs"].run_next()
    assert client.get(job["status_url"]).json["status"] == "incomplete"
    assert client.get(job["result_url"]).json["analysis"]


def test_real_generated_video_validation_without_api(tmp_path):
    video = tmp_path / "generated.mp4"
    subprocess.run([serve_live.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=blue:s=64x64:r=2", "-t", "1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True, timeout=30)
    app = serve_live.create_app(tmp_path / "store", runner=fake_runner, start_worker=False)
    response = upload(app.test_client(), body=video.read_bytes())
    assert response.status_code == 202
    assert app.extensions["argon_jobs"].run_next()
