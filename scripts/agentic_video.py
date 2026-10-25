#!/usr/bin/env python3
"""Submit an Argon video Interaction, preserve its trace, then remove uploads.

The create/get helpers make one request each for hosted job handlers. The CLI
adds local media validation, upload, bounded polling and recorded cleanup.
This is an optional adapter; the measured Generate Content baseline is unchanged.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from google import genai
from google.genai import types
from imageio_ffmpeg import get_ffmpeg_exe

try:
    from .analyze_full_video import MODEL, MAX_FILE_BYTES, MIME_TYPES, build_prompt, _error, _wait_for_file
    from .model_ledger import ModelLedger, _safe
    from .prepare_video import inspect_media, sha256_file
except ImportError:
    from analyze_full_video import MODEL, MAX_FILE_BYTES, MIME_TYPES, build_prompt, _error, _wait_for_file
    from model_ledger import ModelLedger, _safe
    from prepare_video import inspect_media, sha256_file

PENDING = {"queued", "in_progress"}
TERMINAL = {"completed", "incomplete", "failed", "cancelled", "budget_exceeded"}
_URL = re.compile(r'https?://[^\s<>"\']+')


def create_client():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key or not key.strip():
        raise ValueError("Set GEMINI_API_KEY or GOOGLE_API_KEY privately.")
    client = genai.Client(vertexai=False, api_key=key.strip(), http_options=types.HttpOptions(
        api_version="v1beta", timeout=60_000, retry_options=types.HttpRetryOptions(attempts=1)))
    # SDK 2.33 translates one legacy attempt into one Interactions retry, and
    # normalizes zero to one during Client construction. Disable retries in its
    # generated resource configuration; a mock-transport test guards this seam.
    client.interactions.sdk_configuration.retry_config.strategy = "none"
    return client


def canonical_youtube_url(value):
    """Accept one whole public-video reference, never silently drop offsets."""
    if not isinstance(value, str):
        raise ValueError("YouTube URL must be a string.")
    uri = urlsplit(value)
    if uri.scheme != "https" or uri.username or uri.password or uri.port or uri.fragment:
        raise ValueError("Use an HTTPS YouTube video URL without credentials, ports or fragments.")
    if uri.hostname in {"www.youtube.com", "youtube.com"} and uri.path == "/watch":
        query = parse_qsl(uri.query, keep_blank_values=True)
        if len(query) != 1 or query[0][0] != "v":
            raise ValueError("YouTube watch URLs must contain only the video ID, without offsets or playlists.")
        video_id = query[0][1]
    elif uri.hostname == "youtu.be" and not uri.query:
        video_id = uri.path.removeprefix("/")
    else:
        raise ValueError("Use a youtube.com/watch?v=ID or youtu.be/ID video URL.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Invalid YouTube video ID.")
    return f"https://www.youtube.com/watch?v={video_id}", video_id


def interaction_request(*, video_uri, mime_type=None, prompt, max_output_tokens=8192,
                        thinking="medium", response_schema=None):
    uri = urlsplit(video_uri)
    if uri.scheme != "https" or not uri.hostname or uri.username or uri.password:
        raise ValueError("Video URI must be HTTPS without embedded credentials.")
    is_youtube = uri.hostname in {"youtube.com", "www.youtube.com", "youtu.be"}
    if is_youtube:
        video_uri, _ = canonical_youtube_url(video_uri)
    elif mime_type not in MIME_TYPES.values():
        raise ValueError("Unsupported video MIME type.")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 20_000:
        raise ValueError("A nonempty prompt of at most 20,000 characters is required.")
    if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 32768:
        raise ValueError("max_output_tokens must be 1–32768.")
    if thinking not in {"low", "medium", "high"}:
        raise ValueError("Unsupported thinking level.")
    video_part = {"type": "video", "uri": video_uri, "processing": "agentic", "resolution": "medium"}
    if not is_youtube:
        video_part["mime_type"] = mime_type
    request = {"model": MODEL, "background": True, "store": True,
            "input": [video_part,
                      {"type": "text", "text": prompt}],
            "generation_config": {"max_output_tokens": max_output_tokens, "thinking_level": thinking}}
    if response_schema is not None:
        if not isinstance(response_schema, dict):
            raise ValueError("response_schema must be a JSON Schema object.")
        # Reject Python-only/nonfinite values before creating remote resources.
        json.dumps(response_schema, allow_nan=False)
        request["response_format"] = {"type": "text", "mime_type": "application/json", "schema": response_schema}
    return request


def create_video_interaction(client, **kwargs):
    """One submission; caller must persist the returned ID before polling.

    Use create_client() to disable SDK retries. An uncertain create failure is
    not safe to resubmit automatically because it may already have started.
    """
    return client.interactions.create(**interaction_request(**kwargs), timeout=60)


def get_video_interaction(client, interaction_id):
    if not isinstance(interaction_id, str) or not interaction_id or len(interaction_id) > 2048:
        raise ValueError("A nonempty interaction ID is required.")
    return client.interactions.get(id=interaction_id, timeout=60)


def safe_payload(value):
    """SDK data only; redact credentials and signed URL queries before saving."""
    if type(value).__module__.startswith("google.genai.") and hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", exclude_none=True)
    value = _safe(value)

    def visit(item):
        if isinstance(item, dict):
            return {key: visit(val) for key, val in item.items()}
        if isinstance(item, list):
            return [visit(val) for val in item]
        if isinstance(item, str):
            def redact(match):
                url = urlsplit(match.group())
                if url.hostname in {"youtube.com", "www.youtube.com", "youtu.be"}:
                    try:
                        # Canonical public video IDs are provenance, not secrets.
                        return canonical_youtube_url(match.group())[0]
                    except ValueError:
                        pass
                return urlunsplit((url.scheme, url.netloc, url.path,
                                   "REDACTED" if url.query else "", ""))
            return _URL.sub(redact, item)
        return item
    return visit(value)


def normalize_interaction(interaction):
    payload = safe_payload(interaction)
    steps = payload.get("steps") or []
    # Long decode can return multiple model_output steps. Preserve all of them.
    text = "\n".join(part.get("text", "") for step in steps if step.get("type") == "model_output"
                     for part in (step.get("content") or []) if part.get("type") == "text")
    if not text:
        text = payload.get("output_text") or ""
    return {"interaction_id": payload.get("id"), "status": payload.get("status"),
            "model_returned": payload.get("model"), "output_text": text, "steps": steps,
            "usage": payload.get("usage"), "errors": payload.get("errors") or [],
            "navigation_calls": sum(s.get("type") == "processing_call" for s in steps),
            "navigation_results": sum(s.get("type") == "processing_result" for s in steps)}


def _save(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(safe_payload(value), indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def analyze_agentic_video(video: Path | None = None, out: Path | None = None, *, media_kind: str, question=None,
                          max_output_tokens=8192, thinking="medium", poll_seconds=2,
                          timeout_seconds=600, youtube_url=None, source_duration_seconds=None,
                          prompt_override=None, response_schema=None, client_factory=create_client):
    if (video is None) == (youtube_url is None):
        raise ValueError("Provide exactly one local video or YouTube URL.")
    if out is None:
        raise ValueError("A new output directory is required.")
    out = Path(out).expanduser().resolve()
    if out.exists():
        raise ValueError("Output already exists; choose a new directory.")
    if media_kind not in {"general", "fictional", "synthetic"}:
        raise ValueError("Choose general, fictional or synthetic demonstration footage.")
    if question is not None:
        if not isinstance(question, str) or not question.strip() or len(question) > 2000:
            raise ValueError("Question must contain 1–2000 characters.")
        question = question.strip()
    if prompt_override is not None and question is not None:
        raise ValueError("Use either question or an exact prompt_override, not both.")
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive and finite.")
    if not math.isfinite(poll_seconds) or not 0 <= poll_seconds <= 60:
        raise ValueError("poll_seconds must be between zero and 60.")
    if youtube_url is not None:
        youtube_url, video_id = canonical_youtube_url(youtube_url)
        if (type(source_duration_seconds) not in {int, float} or not math.isfinite(source_duration_seconds)
                or source_duration_seconds <= 0):
            raise ValueError("YouTube input requires a positive finite source_duration_seconds from supplied metadata.")
        source = {"kind": "youtube", "url": youtube_url, "youtube_id": video_id,
                  "duration_seconds": source_duration_seconds, "duration_source": "caller_supplied_not_verified",
                  "basename": None, "sha256": None, "size_bytes": None, "has_audio": None,
                  "transcoded": False, "trimmed": False}
        mime, transport = None, "youtube_url"
    else:
        if source_duration_seconds is not None:
            raise ValueError("Local video duration is measured; do not supply source_duration_seconds.")
        video = Path(video).expanduser().resolve()
        if not video.is_file() or video.suffix.lower() not in MIME_TYPES:
            raise ValueError("An existing supported video file is required.")
        if not 0 < video.stat().st_size <= MAX_FILE_BYTES:
            raise ValueError("Video is empty or exceeds the conservative 2 GB limit.")
        source = {"kind": "local_file", "basename": video.name, "sha256": sha256_file(video),
                  "size_bytes": video.stat().st_size, **inspect_media(get_ffmpeg_exe(), video),
                  "duration_source": "local_media_probe", "transcoded": False, "trimmed": False}
        mime, transport = MIME_TYPES[video.suffix.lower()], "files_api"
    prompt = prompt_override if prompt_override is not None else build_prompt(media_kind, source["duration_seconds"], question)
    # Validate configuration before any upload or remote resource is created.
    request = interaction_request(video_uri=youtube_url or "https://example.invalid/validated-later", mime_type=mime,
                                  prompt=prompt, max_output_tokens=max_output_tokens, thinking=thinking,
                                  response_schema=response_schema)
    client = client_factory()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except Exception:
        client.close()
        raise
    ledger = ModelLedger(out / "file-calls.jsonl", source_mapper=lambda _: source)
    if transport == "files_api":
        ledger.instrument_files(client, role="agentic_video")
    result = {"schema_version": 1, "status": "started", "source": source,
              "media_kind": media_kind, "question": question, "clinical_data_supplied": False,
              "model_requested": MODEL, "interaction_id": None, "provider_status": None,
              "settings": {"api": "interactions", "api_version": "v1beta", "background": True,
                           "store": True, "processing": "agentic", "resolution": "medium",
                           "thinking_level": thinking, "max_output_tokens": max_output_tokens,
                           "transport": transport, "structured_output": response_schema is not None,
                           "poll_seconds": poll_seconds, "timeout_seconds": timeout_seconds,
                           "automatic_create_retry": False},
              "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "cost_usd": None, "usage": None, "navigation_calls": 0, "navigation_results": 0,
              "file_cleanup": {"applicable": transport == "files_api", "attempted": False, "api_accepted": None},
              "interaction_cleanup": {"attempted": False, "api_accepted": None},
              "cleanup_verified": False, "create_outcome_unknown": False,
              "interaction_recording_errors": []}
    _save(out / "result.json", result)
    (out / "prompt.txt").write_text(prompt, encoding="utf-8")
    file_name = None
    interaction_id = None
    provider_status = None
    create_started = False
    create_rejected = False

    def call(operation, fn, params):
        started = time.monotonic()
        record = {"operation": operation, "request": safe_payload(params)}
        try:
            response = fn()
            record.update(status="success", response=safe_payload(response))
            return response
        except Exception as exc:
            record.update(status="error", error=safe_payload(_error(exc)))
            raise
        finally:
            record["elapsed_seconds"] = time.monotonic() - started
            try:
                with (out / "interaction-calls.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record) + "\n")
            except Exception as exc:
                result["interaction_recording_errors"].append({"operation": operation,
                                                               "class": type(exc).__name__})

    def snapshot(interaction):
        nonlocal interaction_id, provider_status
        normalized = normalize_interaction(interaction)
        interaction_id = normalized["interaction_id"] or interaction_id
        provider_status = normalized["status"]
        result.update(interaction_id=interaction_id, provider_status=provider_status,
                      navigation_calls=max(result["navigation_calls"], normalized["navigation_calls"]),
                      navigation_results=max(result["navigation_results"], normalized["navigation_results"]))
        for key in ("model_returned", "usage"):
            if normalized[key] is not None:
                result[key] = normalized[key]
        _save(out / "interaction.json", safe_payload(interaction))
        if normalized["output_text"] or not (out / "analysis.md").exists():
            (out / "analysis.md").write_text(normalized["output_text"], encoding="utf-8")
        _save(out / "result.json", result)
        return normalized

    try:
        if transport == "files_api":
            uploaded = client.files.upload(file=video, config=types.UploadFileConfig(
                mime_type=mime, display_name="argon-agentic-video"))
            file_name = uploaded.name
            if not file_name:
                raise RuntimeError("Upload returned no file name.")
            uploaded = _wait_for_file(client, uploaded, timeout=timeout_seconds)
            if not uploaded.uri:
                raise RuntimeError("Active upload returned no URI.")
            request["input"][0]["uri"] = uploaded.uri
        _save(out / "request.json", request)
        create_started = True
        interaction = call("interactions.create", lambda: create_video_interaction(
            client, video_uri=request["input"][0]["uri"], mime_type=mime, prompt=prompt,
            max_output_tokens=max_output_tokens, thinking=thinking, response_schema=response_schema), request)
        current = snapshot(interaction)
        if not interaction_id:
            raise RuntimeError("Create returned no interaction ID; do not resubmit automatically.")
        deadline = time.monotonic() + timeout_seconds
        while provider_status in PENDING:
            if time.monotonic() >= deadline:
                raise TimeoutError("Background interaction exceeded the polling deadline.")
            time.sleep(min(poll_seconds, max(0, deadline - time.monotonic())))
            interaction = call("interactions.get", lambda: get_video_interaction(client, interaction_id),
                               {"id": interaction_id})
            current = snapshot(interaction)
        result["status"] = ("completed" if provider_status == "completed" and current["output_text"]
                            else "incomplete" if provider_status == "completed" else provider_status)
        if provider_status not in TERMINAL:
            result["status"] = "failed"
            result["error"] = {"class": "UnexpectedInteractionState", "status": None}
    except Exception as exc:
        # A definitive validation/auth rejection did not start a remote job.
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        create_rejected = create_started and not interaction_id and code in {400, 401, 403, 404, 422, 429}
        result.update(status="failed", error=safe_payload(_error(exc)),
                      create_outcome_unknown=create_started and not interaction_id and not create_rejected)
        raise
    finally:
        # Cancel a known unfinished job before deleting its input. If cancellation
        # is unconfirmed, retain remote resources and IDs for recovery.
        if interaction_id and provider_status not in TERMINAL:
            try:
                cancelled = call("interactions.cancel", lambda: client.interactions.cancel(
                    id=interaction_id, timeout=60), {"id": interaction_id})
                snapshot(cancelled)
            except Exception as exc:
                result["cancel_error"] = safe_payload(_error(exc))
        can_delete = (interaction_id is None and (not create_started or create_rejected)) or provider_status in TERMINAL
        if interaction_id and can_delete:
            result["interaction_cleanup"]["attempted"] = True
            try:
                call("interactions.delete", lambda: client.interactions.delete(id=interaction_id, timeout=60),
                     {"id": interaction_id})
                result["interaction_cleanup"]["api_accepted"] = True
            except Exception as exc:
                result["interaction_cleanup"].update(api_accepted=False, error=safe_payload(_error(exc)))
        if file_name and can_delete:
            result["file_cleanup"]["attempted"] = True
            try:
                client.files.delete(name=file_name)
                result["file_cleanup"]["api_accepted"] = True
            except Exception as exc:
                result["file_cleanup"].update(api_accepted=False, error=safe_payload(_error(exc)))
        elif file_name:
            result["file_cleanup"]["deferred_reason"] = "Interaction outcome is not confirmed terminal."
            result["file_cleanup"]["file_name"] = file_name
        result["recording_errors"] = ledger.recording_errors
        result["finished_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        _save(out / "result.json", result)
        client.close()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--youtube-url")
    parser.add_argument("--duration-seconds", dest="source_duration_seconds", type=float)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--media-kind", choices=("general", "fictional", "synthetic"), required=True)
    parser.add_argument("--question")
    parser.add_argument("--max-output-tokens", type=int, default=8192)
    parser.add_argument("--thinking", choices=("low", "medium", "high"), default="medium")
    parser.add_argument("--timeout-seconds", type=float, default=600)
    args = parser.parse_args(argv)
    try:
        result = analyze_agentic_video(**vars(args))
    except Exception as exc:
        parser.exit(1, f"Agentic analysis failed ({type(exc).__name__}); inspect the private output folder.\n")
    print(json.dumps({key: result.get(key) for key in ("status", "provider_status", "model_returned",
          "usage", "navigation_calls", "navigation_results", "file_cleanup", "interaction_cleanup")}, indent=2))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
