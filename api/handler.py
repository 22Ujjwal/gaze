"""Vercel entry point: short requests advance durable, gated Argon jobs.

All state records are immutable. A create-only account claim permits one active
job; a second create-only submission claim prevents duplicate model starts.
If a function dies after submission but before saving its ID, we stop and ask
for operator recovery. Retrying a possibly billed request is never automatic.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import tempfile
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, request
from google.genai import types
from imageio_ffmpeg import get_ffmpeg_exe
from werkzeug.exceptions import HTTPException

from scripts.hosted_storage import BlobStore
from scripts.agentic_video import (create_client, create_video_interaction,
                                  get_video_interaction, normalize_interaction)
from scripts.analyze_full_video import CONTEXT_TOKENS, MODEL, MIME_TYPES, build_prompt
from scripts.prepare_video import inspect_media, sha256_file

MAX_BYTES = 100 * 1024 * 1024
MAX_SECONDS = 3 * 60 * 60
MAX_OUTPUT = 8192
COOKIE = "argon_session"
JOB_ID = re.compile(r"^[a-f0-9]{32}$")
TERMINAL = {"completed", "incomplete", "failed", "cancelled", "budget_exceeded"}


class ApiError(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status


def signed(value, secret):
    body = base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode().rstrip("=")
    return body + "." + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def verified(token, secret, scope):
    try:
        body, signature = token.split(".")
        expected = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return None
        value = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return value if value.get("scope") == scope and value.get("exp", 0) > time.time() else None
    except (ValueError, TypeError, AttributeError):
        return None


def create_app(*, store=None, client_factory=create_client, inspector=None, config=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=32 * 1024, SECRET=os.environ.get("ARGON_SESSION_SECRET", ""),
                      ACCESS=os.environ.get("ARGON_DEMO_ACCESS_CODE", ""),
                      ORIGIN=os.environ.get("ARGON_ALLOWED_ORIGIN", "https://argon-hospital.vercel.app"))
    app.config.update(config or {})
    storage = store or BlobStore()
    inspect = inspector or (lambda path: inspect_media(get_ffmpeg_exe(), path))

    def key(job, name):
        return f"hosted/jobs/{job}/{name}.json"

    def read(job, name):
        return storage.get(key(job, name))

    def write(job, name, value):
        return storage.create(key(job, name), value)

    def sign(value):
        return signed(value, app.config["SECRET"])

    def session():
        value = verified(request.cookies.get(COOKIE), app.config["SECRET"], "session")
        if not value:
            raise ApiError("Unlock the team demo first.", 401)
        return value

    def authorize(job):
        owner = session()["owner"]
        capability = verified(request.headers.get("X-Argon-Job-Token"), app.config["SECRET"], "job")
        if not JOB_ID.fullmatch(job) or not capability or capability.get("job_id") != job or capability.get("owner") != owner:
            raise ApiError("Job not found or access expired.", 404)
        meta = read(job, "request")
        if not meta or meta["owner"] != owner:
            raise ApiError("Job not found or access expired.", 404)
        return meta

    def active_claim():
        paths = sorted(storage.paths("hosted/account/claims/"))
        return (paths[-1], storage.get(paths[-1])) if paths else (None, None)

    def reserve(job):
        last_path, last = active_claim()
        if last and last["job_id"] == job:
            return
        if last and not read(last["job_id"], "released"):
            raise ApiError("The team already has an active job. Finish or cancel it first.", 409)
        sequence = int(Path(last_path).stem) + 1 if last_path else 0
        if not storage.create(f"hosted/account/claims/{sequence:08d}.json", {"job_id": job, "created": time.time()}):
            raise ApiError("Another request reserved the active job slot. Retry this request ID.", 409)

    def require_active(job):
        _, active = active_claim()
        if not active or active["job_id"] != job:
            raise ApiError("This job does not own the active slot.", 409)

    @contextmanager
    def operation(job):
        prefix = f"hosted/jobs/{job}/operations/"
        claims = sorted(storage.paths(prefix + "claims/"))
        sequence = int(Path(claims[-1]).stem) + 1 if claims else 0
        if claims and not storage.get(prefix + f"done/{sequence - 1:08d}.json"):
            raise ApiError("A request is already advancing this job. Retry polling; if it remains stuck, operator recovery is required.", 409)
        claim = prefix + f"claims/{sequence:08d}.json"
        if not storage.create(claim, {"at": time.time()}):
            raise ApiError("Another request is advancing this job. Retry polling.", 409)
        try:
            yield
        finally:
            storage.create(prefix + f"done/{sequence:08d}.json", {"at": time.time()})

    def exclusive(fn):
        @wraps(fn)
        def wrapped(job):
            authorize(job)
            with operation(job):
                return fn(job)
        return wrapped

    def safe_error(exc):
        code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        return {"class": type(exc).__name__, "status": code if isinstance(code, int) else None}

    def cleanup(job, meta, client):
        terminal = read(job, "terminal")
        if not terminal:
            return
        resources = read(job, "upload") or {}
        interaction = read(job, "interaction") or {}
        actions = [("file", resources.get("name"), lambda name: client.files.delete(name=name)),
                   ("interaction", interaction.get("id"), lambda name: client.interactions.delete(id=name, timeout=60)),
                   ("blob", meta["upload_path"], storage.delete)]
        failures = {}
        for kind, identifier, remove in actions:
            if read(job, f"cleanup-{kind}"):
                continue
            if kind == "file" and read(job, "upload-unknown"):
                failures[kind] = {"class": "UnknownUploadOutcome"}
                continue
            try:
                if identifier:
                    remove(identifier)
                write(job, f"cleanup-{kind}", {"api_accepted": True, "at": time.time()})
            except Exception as exc:
                if getattr(exc, "code", None) == 404 or getattr(exc, "status_code", None) == 404:
                    write(job, f"cleanup-{kind}", {"api_accepted": True, "already_absent": True})
                else:
                    failures[kind] = safe_error(exc)
        if not failures:
            write(job, "released", {"at": time.time()})
        return failures

    def view(job, meta):
        terminal, upload, interaction = read(job, "terminal"), read(job, "upload"), read(job, "interaction")
        attention = read(job, "attention")
        unknown_upload = read(job, "upload-unknown")
        recovery_required = bool(attention or unknown_upload)
        stage = ("attention_required" if recovery_required else "finished" if terminal else "generating" if interaction
                 else "submitting" if read(job, "submission-claim") else "processing" if upload
                 else "transferring" if read(job, "transfer-claim") else "awaiting_upload")
        result = terminal.get("result") if terminal else None
        return {"job_id": job, "status": terminal["status"] if terminal else stage, "stage": stage,
                "question": meta["question"], "media_kind": meta["media_kind"],
                "recovery_required": recovery_required,
                "source": read(job, "source"), "result": result,
                "prompt": (read(job, "prompt") or {}).get("text"),
                "token_preflight": read(job, "tokens"), "error": (terminal or attention or {}).get("error"),
                "cleanup": {kind: read(job, f"cleanup-{kind}") for kind in ("file", "interaction", "blob")},
                "released": bool(read(job, "released"))}

    def advance(job, meta, client):
        if read(job, "terminal"):
            cleanup(job, meta, client)
            return
        if read(job, "attention"):
            return
        interaction = read(job, "interaction")
        if interaction:
            current = normalize_interaction(get_video_interaction(client, interaction["id"]))
            if current["status"] in TERMINAL:
                # Persist output before deleting the provider's stored interaction.
                status = current["status"]
                if status == "completed" and not current["output_text"]:
                    status = "incomplete"
                write(job, "terminal", {"status": status, "result": current, "at": time.time()})
                cleanup(job, meta, client)
            return
        upload = read(job, "upload")
        if not upload:
            return
        file = client.files.get(name=upload["name"])
        state = getattr(file.state, "name", file.state)
        if state == "PROCESSING":
            return
        if state != "ACTIVE":
            write(job, "terminal", {"status": "failed", "error": {"class": "FileProcessingFailed"}})
            cleanup(job, meta, client)
            return
        if not write(job, "submission-claim", {"at": time.time()}):
            return
        submitted = False
        provider_response_received = False
        returned_id = None
        try:
            source = read(job, "source")
            prompt = build_prompt(meta["media_kind"], source["duration_seconds"], meta["question"])
            parts = [types.Part(file_data=types.FileData(file_uri=file.uri, mime_type=meta["mime_type"])), types.Part(text=prompt)]
            tokens = client.models.count_tokens(model=MODEL, contents=parts).total_tokens
            if type(tokens) is not int or tokens < 0:
                raise ValueError("Token preflight returned no count.")
            write(job, "tokens", {"input_tokens": tokens, "kind": "static_default_estimate",
                                  "context_limit": CONTEXT_TOKENS, "reserved_output": MAX_OUTPUT})
            if tokens + MAX_OUTPUT > CONTEXT_TOKENS:
                write(job, "terminal", {"status": "budget_exceeded", "error": {"class": "ContextLimit"}})
                cleanup(job, meta, client)
                return
            write(job, "prompt", {"text": prompt})
            submitted = True
            interaction = create_video_interaction(client, video_uri=file.uri, mime_type=meta["mime_type"],
                                                   prompt=prompt, max_output_tokens=MAX_OUTPUT)
            provider_response_received = True
            returned_id = interaction.id
            if not interaction.id:
                raise ValueError("Submission returned no interaction ID.")
            if not write(job, "interaction", {"id": interaction.id, "at": time.time()}):
                raise RuntimeError("Interaction ID could not be saved exclusively.")
        except Exception as exc:
            # A Blob write can also return 403. Once create returned, that is
            # never evidence that the provider rejected the model request.
            definitive = not provider_response_received and (getattr(exc, "code", None) or getattr(exc, "status_code", None)) in {400, 401, 403, 404, 422, 429}
            if submitted and not definitive:
                write(job, "attention", {"error": {**safe_error(exc), "create_outcome_unknown": True},
                                         "returned_interaction_id": returned_id})
            else:
                write(job, "terminal", {"status": "failed", "error": safe_error(exc)})
                cleanup(job, meta, client)

    @app.before_request
    def boundary():
        if request.method == "OPTIONS":
            raise ApiError("Cross-origin access is disabled.", 403)
        if not app.config["SECRET"] or not app.config["ACCESS"]:
            raise ApiError("Hosted jobs are not configured.", 503)
        allowed = {app.config["ORIGIN"]}
        if os.environ.get("VERCEL_URL"):
            allowed.add("https://" + os.environ["VERCEL_URL"])
        expected = next((origin for origin in allowed if urlsplit(origin).netloc == request.host), None)
        if not expected:
            raise ApiError("Unexpected host.", 403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise ApiError("Cross-origin access is disabled.", 403)
        origin = request.headers.get("Origin")
        if (origin and origin != expected) or (request.method != "GET" and not origin):
            raise ApiError("A same-origin request is required.", 403)

    @app.after_request
    def headers(response):
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer"})
        return response

    @app.errorhandler(ApiError)
    def expected_error(exc):
        return jsonify(error=exc.message), exc.status

    @app.errorhandler(Exception)
    def unexpected_error(exc):
        if isinstance(exc, HTTPException):
            return jsonify(error=exc.name), exc.code
        return jsonify(error="Request failed. No automatic model retry was attempted.", detail=safe_error(exc)), 502

    @app.get("/api/hosted/config")
    def configuration():
        return jsonify(model=MODEL, processing="agentic", max_upload_bytes=MAX_BYTES,
                       max_duration_seconds=MAX_SECONDS, max_question_chars=2000,
                       authenticated=bool(verified(request.cookies.get(COOKIE), app.config["SECRET"], "session")),
                       direct_upload=True, patient_data_allowed=False,
                       cleanup="Polling or explicit cancellation requests cleanup; closing the page does not.")

    @app.post("/api/hosted/session")
    def login():
        code = (request.get_json(silent=True) or {}).get("access_code", "")
        if not isinstance(code, str) or not hmac.compare_digest(code.encode(), app.config["ACCESS"].encode()):
            raise ApiError("Incorrect demo access code.", 401)
        old = verified(request.cookies.get(COOKIE), app.config["SECRET"], "session")
        value = {"scope": "session", "owner": old["owner"] if old else secrets.token_hex(16), "exp": time.time() + 8 * 3600}
        response = jsonify(authenticated=True)
        response.set_cookie(COOKIE, sign(value), secure=True, httponly=True, samesite="Strict", max_age=8 * 3600, path="/")
        return response

    @app.post("/api/hosted/jobs")
    def create_job():
        owner = session()["owner"]
        body = request.get_json(silent=True) or {}
        filename, size = body.get("filename", ""), body.get("size_bytes")
        source_hash = body.get("source_sha256", "")
        suffix = Path(filename).suffix.lower() if isinstance(filename, str) else ""
        if suffix not in MIME_TYPES or type(size) is not int or not 0 < size <= MAX_BYTES:
            raise ApiError("Choose a supported video no larger than 100 MiB.")
        if not isinstance(source_hash, str) or not re.fullmatch(r"[a-f0-9]{64}", source_hash):
            raise ApiError("Compute the source SHA-256 before reserving this job.")
        question = body.get("question") or None
        if question is not None and (not isinstance(question, str) or not question.strip() or len(question) > 2000):
            raise ApiError("Question must be at most 2000 characters.")
        media_kind = body.get("media_kind", "general")
        request_id = body.get("request_id", "")
        if media_kind not in {"general", "fictional", "synthetic"} or not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", request_id):
            raise ApiError("Invalid media kind or request ID.")
        if body.get("rights_confirmed") is not True:
            raise ApiError("Confirm this is permitted demonstration footage without patient data.")
        job = hmac.new(app.config["SECRET"].encode(), f"job:{owner}:{request_id}".encode(), hashlib.sha256).hexdigest()[:32]
        meta = {"owner": owner, "size_bytes": size, "suffix": suffix, "mime_type": MIME_TYPES[suffix],
                "source_sha256": source_hash,
                "question": question.strip() if question else None, "media_kind": media_kind,
                "upload_path": f"hosted/uploads/{job}/source{suffix}"}
        existing = read(job, "request")
        if existing and any(existing.get(k) != v for k, v in meta.items()):
            raise ApiError("This request ID belongs to different input. Use a new request ID.", 409)
        if not existing:
            write(job, "request", {**meta, "created": time.time()})
            existing = read(job, "request")
            if not existing or any(existing.get(k) != v for k, v in meta.items()):
                raise ApiError("A concurrent request used this request ID for different input.", 409)
        if not read(job, "terminal"):
            reserve(job)
        capability = sign({"scope": "upload", "job_id": job, "owner": owner, "pathname": meta["upload_path"],
                           "size_bytes": size, "mime_type": meta["mime_type"], "exp": time.time() + 900})
        return jsonify(job_id=job, job_token=sign({"scope": "job", "job_id": job, "owner": owner, "exp": time.time() + 8 * 3600}),
                       upload_path=meta["upload_path"], upload_capability=capability,
                       status=view(job, meta)["status"]), 201

    @app.post("/api/hosted/jobs/<job>/start")
    @exclusive
    def start(job):
        meta = authorize(job)
        require_active(job)
        if read(job, "terminal") or read(job, "upload") or not write(job, "transfer-claim", {"at": time.time()}):
            return jsonify(view(job, meta)), 202
        client = client_factory()
        uploading = False
        upload_response_received = False
        returned_file_name = None
        try:
            with tempfile.TemporaryDirectory(prefix="argon-") as folder:
                video = Path(folder) / ("source" + meta["suffix"])
                size = storage.download(meta["upload_path"], video, MAX_BYTES)
                if size != meta["size_bytes"]:
                    raise ValueError("Uploaded byte count differs from reservation.")
                source = {"size_bytes": size, "sha256": sha256_file(video), **inspect(video)}
                if source["sha256"] != meta["source_sha256"]:
                    raise ValueError("Uploaded content differs from the reserved SHA-256.")
                if not math.isfinite(source["duration_seconds"]) or not 0 < source["duration_seconds"] <= MAX_SECONDS:
                    raise ValueError("Video duration is outside the three-hour demo limit.")
                write(job, "source", source)
                uploading = True
                uploaded = client.files.upload(file=video, config=types.UploadFileConfig(mime_type=meta["mime_type"], display_name="argon-hosted-demo"))
                upload_response_received = True
                returned_file_name = uploaded.name
                if not uploaded.name:
                    raise ValueError("Upload returned no file name.")
                write(job, "upload", {"name": uploaded.name})
            # Polling advances processing and submission in a separate short request.
        except Exception as exc:
            definitive = not upload_response_received and (getattr(exc, "code", None) or getattr(exc, "status_code", None)) in {400, 401, 403, 404, 422, 429}
            if uploading and not read(job, "upload") and not definitive:
                write(job, "upload-unknown", {"at": time.time(), "error": safe_error(exc),
                                              "returned_file_name": returned_file_name})
            write(job, "terminal", {"status": "failed", "error": safe_error(exc)})
            cleanup(job, meta, client)
        finally:
            client.close()
        return jsonify(view(job, meta)), 202

    @app.get("/api/hosted/jobs/<job>")
    @exclusive
    def poll(job):
        meta = authorize(job)
        client = client_factory()
        try:
            advance(job, meta, client)
        finally:
            client.close()
        return jsonify(view(job, meta))

    @app.delete("/api/hosted/jobs/<job>")
    @exclusive
    def cancel(job):
        meta = authorize(job)
        client = client_factory()
        try:
            if not read(job, "terminal"):
                interaction = read(job, "interaction")
                if interaction:
                    current = normalize_interaction(client.interactions.cancel(id=interaction["id"], timeout=60))
                    if current["status"] not in TERMINAL:
                        raise ApiError("Provider cancellation is not yet confirmed. Poll before trying again.", 409)
                    write(job, "terminal", {"status": current["status"], "result": current})
                elif read(job, "submission-claim") or (read(job, "transfer-claim") and not read(job, "upload")):
                    raise ApiError("A request may still be in flight. Operator recovery is required; it will not be resubmitted.", 409)
                else:
                    write(job, "terminal", {"status": "cancelled"})
            cleanup(job, meta, client)
        finally:
            client.close()
        return jsonify(view(job, meta))

    return app


app = create_app()
