#!/usr/bin/env python3
"""Single-user loopback upload jobs, backed by the existing whole-video analyzer."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, request, send_file
from imageio_ffmpeg import get_ffmpeg_exe
from werkzeug.exceptions import RequestEntityTooLarge

try:
    from .analyze_full_video import MODEL, analyze_full_video
    from .prepare_video import inspect_media
except ImportError:
    from analyze_full_video import MODEL, analyze_full_video
    from prepare_video import inspect_media

MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_DURATION_SECONDS = 600
MAX_QUEUED_JOBS = 2
ALLOWED_SUFFIXES = {".mp4", ".mov", ".webm", ".mpeg", ".mpg", ".avi", ".wmv", ".flv", ".3gp"}
PHASES = {"validating", "uploading", "processing", "counting", "generating", "cleanup"}
TERMINAL = {"completed", "incomplete", "failed", "interrupted"}
LIVE_ROOT = Path(__file__).resolve().parents[1] / "live"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class QueueFull(Exception):
    pass


class RequestConflict(Exception):
    pass


class JobStore:
    """One worker and a durable queue; restart never repeats an API request."""

    def __init__(self, root: Path, runner=analyze_full_video, *, start_worker=True):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self._ownership_guard = threading.Lock()
        self._ownership_file = (self.root / "worker.lock").open("a+")
        os.chmod(self.root / "worker.lock", 0o600)
        try:
            fcntl.flock(self._ownership_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._ownership_file.close()
            self._ownership_file = None
            raise RuntimeError("This data directory already belongs to a running local server.") from None
        self.jobs_dir = self.root / "jobs"
        self.jobs_dir.mkdir(exist_ok=True)
        self.uploads_dir = self.root / "uploads"
        self.uploads_dir.mkdir(exist_ok=True)
        self.db_path = self.root / "jobs.sqlite"
        self.runner = runner
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        try:
            with self.connection() as db:
                db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
                    fingerprint TEXT NOT NULL, suffix TEXT NOT NULL,
                    question TEXT NOT NULL, media_kind TEXT NOT NULL,
                    status TEXT NOT NULL, stage TEXT NOT NULL,
                    created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
                    error_code TEXT
                )""")
                db.execute("""UPDATE jobs SET status='interrupted', stage='interrupted',
                    finished_at=?, error_code='server_restarted'
                    WHERE status IN ('queued','running')""", (now(),))
            os.chmod(self.db_path, 0o600)
            if start_worker:
                self.thread = threading.Thread(target=self._worker, name="argon-video-worker", daemon=True)
                self.thread.start()
        except Exception:
            self._release_ownership()
            raise

    def _release_ownership(self):
        with self._ownership_guard:
            if self._ownership_file is not None:
                fcntl.flock(self._ownership_file.fileno(), fcntl.LOCK_UN)
                self._ownership_file.close()
                self._ownership_file = None

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def get(self, job_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    def submit(self, temporary: Path, *, request_id, fingerprint, suffix, question, media_kind):
        with self.lock, self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM jobs WHERE request_id=?", (request_id,)).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise RequestConflict()
                return dict(existing), True
            queued = db.execute("SELECT count(*) FROM jobs WHERE status='queued'").fetchone()[0]
            if queued >= MAX_QUEUED_JOBS:
                raise QueueFull()
            job_id = uuid.uuid4().hex
            folder = self.jobs_dir / job_id
            folder.mkdir(mode=0o700)
            try:
                os.replace(temporary, folder / ("source" + suffix))
                db.execute("""INSERT INTO jobs
                    (id,request_id,fingerprint,suffix,question,media_kind,status,stage,created_at)
                    VALUES (?,?,?,?,?,?,'queued','queued',?)""",
                    (job_id, request_id, fingerprint, suffix, question, media_kind, now()))
                db.commit()
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        self.wake.set()
        return self.get(job_id), False

    def _claim(self):
        with self.lock, self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            # Also prevents an accidental second run_next caller from launching work.
            if db.execute("SELECT 1 FROM jobs WHERE status='running'").fetchone():
                return None
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at,id LIMIT 1").fetchone()
            if not row:
                return None
            db.execute("UPDATE jobs SET status='running', stage='validating', started_at=? WHERE id=?",
                       (now(), row["id"]))
            return dict(row)

    def _progress(self, job_id, phase):
        if phase not in PHASES:
            return
        with self.connection() as db:
            db.execute("UPDATE jobs SET stage=? WHERE id=? AND status='running'", (phase, job_id))

    def run_next(self):
        if self.stop.is_set():
            return False
        job = self._claim()
        if not job:
            return False
        folder = self.jobs_dir / job["id"]
        status, error_code = "failed", None
        try:
            result = self.runner(folder / ("source" + job["suffix"]), folder / "run",
                                 media_kind=job["media_kind"], question=job["question"] or None,
                                 on_progress=lambda stage: self._progress(job["id"], stage))
            status = result.get("status")
            if status not in {"completed", "incomplete", "failed"}:
                status, error_code = "failed", "invalid_worker_result"
            elif result.get("recording_errors", 0):
                status, error_code = "failed", "recording_failed"
            elif status == "failed":
                error_code = "analysis_failed"
        except Exception:
            # Provider exceptions can contain credentials/request bodies. Preserve
            # the analyzer's local artifact, but return only a stable public code.
            status, error_code = "failed", "analysis_failed"
        with self.connection() as db:
            db.execute("UPDATE jobs SET status=?,stage=?,finished_at=?,error_code=? WHERE id=?",
                       (status, "complete" if status == "completed" else status, now(), error_code, job["id"]))
        return True

    def _worker(self):
        try:
            while not self.stop.is_set():
                if not self.run_next():
                    self.wake.wait(0.5)
                    self.wake.clear()
        finally:
            # A slow generation may outlive close()'s bounded wait. It still
            # owns the queue until the worker has actually finished.
            if self.stop.is_set():
                self._release_ownership()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=1)
            if self.thread.is_alive():
                return
        self._release_ownership()


def create_app(root: Path, *, runner=analyze_full_video, inspector=inspect_media,
               start_worker=True, live_root=LIVE_ROOT) -> Flask:
    app = Flask(__name__, static_folder=None)
    # Allow a small multipart envelope, then enforce the exact file byte limit.
    # Keep this above Werkzeug's 64 KiB read buffer: a pending CR/LF or multipart
    # boundary can otherwise reject a valid large file before it is spooled.
    app.config.update(MAX_CONTENT_LENGTH=MAX_FILE_BYTES + 1024 * 1024,
                      MAX_FORM_MEMORY_SIZE=512 * 1024, MAX_FORM_PARTS=10)
    store = JobStore(root, runner, start_worker=start_worker)
    app.extensions["argon_jobs"] = store
    live_root = Path(live_root)

    def failure(code, message, status):
        return jsonify(error={"code": code, "message": message}), status

    def allowed_origin(value):
        try:
            origin = urlsplit(value)
            host = urlsplit("http://" + request.host)
            return (origin.scheme == "http" and origin.hostname == host.hostname
                    and origin.port == host.port and not origin.username and not origin.password)
        except ValueError:
            return False

    @app.before_request
    def same_origin():
        try:
            host = urlsplit("http://" + request.host)
            allowed = host.hostname in {"127.0.0.1", "localhost"} and not host.username and not host.password
        except ValueError:
            allowed = False
        if not allowed:
            return failure("invalid_host", "This service is available only on localhost.", 403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return failure("cross_origin", "Open the local application to use this endpoint.", 403)
        origin = request.headers.get("Origin")
        referer = request.headers.get("Referer")
        if (origin and not allowed_origin(origin)) or (referer and not allowed_origin(referer)):
            return failure("cross_origin", "Requests must come from this local application.", 403)
        if request.method == "POST" and not origin:
            return failure("origin_required", "Send this request from the local application.", 403)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def too_large(_error):
        return failure("request_too_large", "The upload or form exceeded its limit. Use a video up to 100 MiB and short text fields.", 413)

    def find_job(job_id):
        if not re.fullmatch(r"[a-f0-9]{32}", job_id):
            return None
        return store.get(job_id)

    def public_job(job):
        value = {key: job[key] for key in ("id", "status", "stage", "created_at", "started_at", "finished_at")}
        value["job_id"] = value.pop("id")
        value["has_result"] = (store.jobs_dir / job["id"] / "run" / "result.json").is_file()
        value.update(status_url=f"/api/jobs/{job['id']}", result_url=f"/api/jobs/{job['id']}/result",
                     media_url=f"/api/jobs/{job['id']}/media")
        if job["error_code"]:
            messages = {
                "analysis_failed": "Analysis failed. The original recording and local run artifacts are preserved.",
                "server_restarted": "The server restarted. This job was interrupted and was not automatically repeated.",
                "recording_failed": "Analysis logging was incomplete; this run is not considered successful.",
                "invalid_worker_result": "The worker returned an invalid result.",
            }
            value["error"] = {"code": job["error_code"], "message": messages.get(job["error_code"], "The job failed.")}
        return value

    @app.get("/")
    def index():
        return redirect("/live/")

    @app.get("/live")
    @app.get("/live/")
    @app.get("/live/index.html")
    def live_index():
        if not (live_root / "index.html").is_file():
            return failure("ui_unavailable", "The local frontend has not been installed.", 503)
        return send_file(live_root / "index.html")

    @app.get("/live/assets/<name>")
    def live_asset(name):
        asset = live_root / "assets" / name
        if name not in {"styles.css", "app.js", "state.mjs", "mark.svg", "marked.esm.js", "purify.es.mjs"} or not asset.is_file():
            return failure("not_found", "Asset not found.", 404)
        return send_file(asset)

    @app.get("/api/config")
    def config():
        return jsonify(local_only=True, single_user=True, model=MODEL,
                       max_file_bytes=MAX_FILE_BYTES, max_duration_seconds=MAX_DURATION_SECONDS,
                       max_queued_jobs=MAX_QUEUED_JOBS, max_question_chars=2000,
                       media_kinds=["general", "fictional", "synthetic"])

    @app.post("/api/jobs")
    def submit():
        if len(request.files) != 1 or len(request.files.getlist("file")) != 1:
            return failure("invalid_upload", "Choose one recording to upload.", 400)
        media_kind = request.form.get("media_kind", "general")
        question = request.form.get("question", "").strip()
        request_id = request.form.get("request_id", "")
        if media_kind not in {"general", "fictional", "synthetic"}:
            return failure("invalid_media_kind", "Choose a supported recording type.", 400)
        if len(question) > 2000:
            return failure("question_too_long", "Keep the question within 2,000 characters.", 400)
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,100}", request_id):
            return failure("invalid_request_id", "A new request identifier is required.", 400)
        uploaded = request.files["file"]
        # The original filename never becomes a filesystem path or output field.
        suffix = Path(uploaded.filename or "").suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            return failure("unsupported_file", "Choose a supported video file such as MP4, MOV or WebM.", 400)
        temporary = None
        try:
            digest, size = hashlib.sha256(), 0
            with tempfile.NamedTemporaryFile(dir=store.uploads_dir, suffix=suffix, delete=False) as output:
                temporary = Path(output.name)
                os.chmod(temporary, 0o600)
                while chunk := uploaded.stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        return failure("file_too_large", "The maximum recording size is 100 MiB.", 413)
                    output.write(chunk)
                    digest.update(chunk)
            if size == 0:
                return failure("empty_file", "The recording is empty.", 400)
            try:
                media = inspector(get_ffmpeg_exe(), temporary)
                duration = float(media["duration_seconds"])
                if not 0 < duration <= MAX_DURATION_SECONDS:
                    return failure("duration_limit", "Choose a recording no longer than 10 minutes.", 400)
            except Exception:
                return failure("invalid_media", "The recording could not be validated within the time limit.", 400)
            fingerprint = hashlib.sha256(json.dumps({"source": digest.hexdigest(), "question": question,
                "media_kind": media_kind, "suffix": suffix}, sort_keys=True).encode()).hexdigest()
            try:
                job, reused = store.submit(temporary, request_id=request_id, fingerprint=fingerprint,
                                           suffix=suffix, question=question, media_kind=media_kind)
            except QueueFull:
                return failure("queue_full", "Two recordings are already queued. Try again after one starts.", 429)
            except RequestConflict:
                return failure("request_conflict", "This request identifier already belongs to different inputs.", 409)
            return jsonify(**public_job(job), reused=reused), 200 if reused else 202
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    @app.get("/api/jobs/<job_id>")
    @app.get("/api/jobs/<job_id>/status")
    def status(job_id):
        job = find_job(job_id)
        if not job:
            return failure("not_found", "Job not found.", 404)
        return jsonify(public_job(job))

    @app.get("/api/jobs/<job_id>/result")
    def result(job_id):
        job = find_job(job_id)
        if not job:
            return failure("not_found", "Job not found.", 404)
        if job["status"] not in TERMINAL:
            return jsonify(job_id=job_id, status=job["status"]), 202
        folder = store.jobs_dir / job_id / "run"
        try:
            saved = json.loads((folder / "result.json").read_text())
            # Provider error messages may echo request data; the UI gets only type/status.
            if isinstance(saved.get("error"), dict):
                saved["error"] = {key: saved["error"][key] for key in ("class", "status") if key in saved["error"]}
            cleanup = saved.get("file_cleanup", {})
            if isinstance(cleanup.get("error"), dict):
                cleanup["error"] = {key: cleanup["error"][key] for key in ("class", "status") if key in cleanup["error"]}
            analysis = (folder / "analysis.md").read_text() if (folder / "analysis.md").exists() else ""
        except (OSError, ValueError):
            saved, analysis = None, ""
        return jsonify(job_id=job_id, status=job["status"], analysis=analysis, result=saved,
                       error=public_job(job).get("error"))

    @app.get("/api/jobs/<job_id>/media")
    def media(job_id):
        job = find_job(job_id)
        if not job:
            return failure("not_found", "Job not found.", 404)
        source = store.jobs_dir / job_id / ("source" + job["suffix"])
        if not source.is_file():
            return failure("not_found", "Recording not found.", 404)
        return send_file(source, conditional=True, download_name="recording" + job["suffix"])

    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/local/live"))
    parser.add_argument("--port", type=int, default=8098)
    args = parser.parse_args(argv)
    app = create_app(args.data_root)
    try:
        app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)
    finally:
        app.extensions["argon_jobs"].close()


if __name__ == "__main__":
    main()
