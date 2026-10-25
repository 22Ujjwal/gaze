#!/usr/bin/env python3
"""Serve the upstream TRACER viewer with local provenance and durable call logs.

This is a single-user, loopback-only development server. It does not replace
TRACER's chat loop, tools, or prompts. Chat history remains in upstream memory;
saved SSE transcripts let a user inspect earlier exchanges after a restart.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import tempfile
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from model_ledger import ModelLedger
from prepare_video import DEFAULT_TRACER_REPO, sha256_file


def write_metadata(path: Path, value: dict) -> None:
    """Publish a whole metadata record so concurrent readers never see half JSON."""
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            json.dump(value, temporary, indent=2)
            temporary.flush()
            os.fsync(temporary.fileno())
            os.replace(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)


def parse_event(frame: bytes) -> dict | None:
    """Decode one complete SSE frame without changing the bytes sent upstream."""
    data = b"\n".join(line[5:].lstrip(b" ") for line in frame.splitlines()
                      if line.startswith(b"data:"))
    try:
        event = json.loads(data)
        return event if isinstance(event, dict) else None
    except (ValueError, UnicodeDecodeError):
        return None


def verify_build(store: Path, tracer_repo: Path) -> dict:
    """Reject incomplete builds or provenance changed since their preparation."""
    result = json.loads((store / "build-result.json").read_text())
    if result.get("status") != "completed":
        raise ValueError("Build must complete successfully before serving this store.")
    if sha256_file(store / "manifest.json") != result.get("prepared_manifest_sha256"):
        raise ValueError("Prepared manifest changed after the build; refusing stale provenance.")
    revision = subprocess.run(["git", "-C", str(tracer_repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    if revision != result.get("upstream_commit"):
        raise ValueError("TRACER checkout commit differs from the completed build.")
    return json.loads((store / "manifest.json").read_text())


def read_records(path: Path) -> list[dict]:
    records = []
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                # A concurrent append may leave the last record incomplete.
                continue
    return records


def usage_summary(records: list[dict]) -> dict:
    roles = defaultdict(list)
    for record in records:
        if record.get("operation") == "models.generate_content":
            roles[record["role"]].append(record)
    summary = {}
    for name, calls in roles.items():
        role = {"calls": len(calls), "errors": sum(call.get("status") != "success" for call in calls),
                "calls_with_usage": sum(bool(call.get("usage_metadata")) for call in calls)}
        for field in ("prompt_token_count", "candidates_token_count", "total_token_count",
                      "cached_content_token_count", "thoughts_token_count"):
            values = [(call.get("usage_metadata") or {}).get(field) for call in calls]
            role[field] = sum(values) if all(type(value) is int for value in values) else None
        summary[name] = role
    return summary


def add_run_pages(app, store: Path) -> None:
    """Add a banner, read-only run details, and a copy of each chat stream."""
    from flask import Response, request

    manifest = json.loads((store / "manifest.json").read_text())
    kind = html.escape(manifest["media_kind"])
    seconds = manifest["selection"]["duration_seconds"]
    offset = manifest["selection"]["start_seconds"]
    banner = (
        '<aside style="padding:14px;background:#fff2d6;border:1px solid #cf9d36;'
        'border-radius:8px;margin:0 auto 16px;max-width:1200px;line-height:1.5">'
        f'<strong>Argon Hospital — {kind} video demonstration</strong><br>'
        f'{seconds:.2f} seconds of edited footage; no patient chart was supplied. '
        'The year 2000 is an indexing clock, not a clinical date. '
        f'Minute 00:00 maps to source second {offset:g}; see the manifest for exact offsets. '
        'Actions and reports are model-generated, not verified findings. '
        '<a href="/run-details" target="_blank">Inspect source, usage and saved traces</a>'
        '</aside>'
    )

    @app.after_request
    def record_and_label(response):
        if request.path == "/" and response.mimetype == "text/html":
            page = response.get_data(as_text=True)
            response.set_data(page.replace("<body>", "<body>" + banner, 1))
        if request.path == "/chat/message" and response.mimetype == "text/event-stream":
            transcripts = store / "chat"
            transcripts.mkdir(exist_ok=True)
            exchange = uuid.uuid4().hex
            payload = request.get_json(silent=True) or {}
            # Save only fields used by the upstream endpoint, never headers.
            saved = {key: payload.get(key) for key in ("session_id", "message", "model")}
            saved.update(exchange_id=exchange, started_at=datetime.now(timezone.utc).isoformat(),
                         finished_at=None, status="in_progress", terminal_event=None,
                         event_count=0, stream_exhausted=False)
            metadata = transcripts / f"{exchange}.json"
            write_metadata(metadata, saved)
            original = response.response

            def finish():
                if saved["finished_at"] is not None:
                    return
                terminal = saved["terminal_event"]
                saved["status"] = ("error" if saved.get("stream_error_type") or terminal == "error"
                                   else "complete" if terminal == "reply" else "interrupted")
                saved["finished_at"] = datetime.now(timezone.utc).isoformat()
                write_metadata(metadata, saved)

            def copy_stream():
                pending = b""
                try:
                    with (transcripts / f"{exchange}.sse").open("wb") as output:
                        for chunk in original:
                            encoded = chunk.encode() if isinstance(chunk, str) else chunk
                            output.write(encoded)
                            output.flush()
                            pending += encoded
                            while b"\n\n" in pending:
                                frame, pending = pending.split(b"\n\n", 1)
                                event = parse_event(frame)
                                if event is not None:
                                    saved["event_count"] += 1
                                    if event.get("type") in {"reply", "error"}:
                                        saved["terminal_event"] = event["type"]
                            yield chunk
                        saved["stream_exhausted"] = True
                except Exception as error:
                    saved["stream_error_type"] = type(error).__name__
                    raise
                finally:
                    try:
                        close = getattr(original, "close", None)
                        if close:
                            close()
                    finally:
                        finish()

            response.response = copy_stream()
            # Also covers a response closed before its generator was entered.
            response.call_on_close(finish)
        return response

    @app.get("/run-details")
    def run_details():
        records = read_records(store / "model-calls.jsonl")

        def block(title, value, opened=False):
            content = value if isinstance(value, str) else json.dumps(value, indent=2)
            return (f'<details {"open" if opened else ""}><summary>{html.escape(title)}</summary>'
                    f'<pre>{html.escape(content)}</pre></details>')

        parts = [
            '<!doctype html><html><meta charset="utf-8"><title>Argon Hospital run details</title>',
            '<style>body{font:16px system-ui;max-width:1100px;margin:32px auto;padding:0 20px;'
            'line-height:1.5;color:#18212f}summary{cursor:pointer;font-weight:600;padding:12px 0}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f4f8;padding:16px;'
            'border-radius:8px;font:13px/1.5 monospace}details{border-bottom:1px solid #ccd4df}</style>',
            '<h1>Argon Hospital · run details</h1><p><a href="/">Return to viewer</a></p>',
            f'<p>{kind.capitalize()} scene demonstration. These are actual API responses, not verified '
            'clinical findings. Refresh to load new calls. Calls count SDK operations; token counts '
            'are provider-reported. A token total is null unless every call in that role reported '
            'the counter; missing usage is not zero. Cache/thinking counts are subsets, not extra '
            'tokens to add. Invoice cost and individual HTTP retries/continuations are not '
            'available here. A complete chat means its final reply was saved, not that the browser '
            'received it. Saved transcripts do not restore the upstream conversation after restart.</p>',
            block("API usage by role", usage_summary(records), True),
            block("Source and exact video intervals", manifest),
        ]
        result = store / "build-result.json"
        if result.exists():
            parts.append(block("Build result", json.loads(result.read_text())))
        notes = store / "audit-notes.json"
        if notes.exists():
            parts.append(block("Audit notes on preserved records", json.loads(notes.read_text()), True))
        for path in sorted((store / "chat").glob("*.json"), key=lambda p: p.stat().st_mtime):
            try:
                saved = json.loads(path.read_text())
            except (OSError, ValueError):
                parts.append(block("Chat metadata unavailable", "The record is incomplete or unreadable. Refresh to retry."))
                continue
            status = saved.get("status", "unknown (legacy transcript)")
            parts.append(block(f"Chat exchange · {status}", saved))
            transcript = path.with_suffix(".sse")
            if transcript.exists():
                # Omit the last frame unless it has its SSE delimiter; it may
                # still be appending. Preserve the raw file for inspection.
                events = [event for frame in transcript.read_bytes().split(b"\n\n")[:-1]
                          if (event := parse_event(frame)) is not None]
                parts.append(block(f"Saved tool inputs, evidence and response events · {status}", events))
        for index, record in enumerate(records, 1):
            title = (f'{index}. {record.get("role", "files")} · {record["operation"]} · '
                     f'{record.get("model_served") or record.get("model_requested") or ""} · '
                     f'{record.get("status", "unknown")}')
            parts.append(block(title, record))
        return Response("\n".join(parts) + "</html>", mimetype="text/html")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--tracer-repo", type=Path, default=DEFAULT_TRACER_REPO)
    parser.add_argument("--model", default="gemini-4-argon")
    parser.add_argument("--port", type=int, default=8096)
    args = parser.parse_args(argv)
    store = args.store.expanduser().resolve()
    tracer_repo = args.tracer_repo.expanduser().resolve()
    try:
        manifest = verify_build(store, tracer_repo)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    os.environ.update({"TRACER_DATA_ROOT": str(store), "TRACER_RESULTS_ROOT": str(store / "results"),
                       "TRACER_CACHE_ROOT": str(store / "cache"), "TRACER_LOCAL_TZ": "UTC",
                       "GEMINI_AUTH": "api_key", "VIDEO_TOOL_MODEL": args.model})
    sys.path.insert(0, str(tracer_repo))
    from tracer.backends import gemini
    from tracer.viewer.app import create_app

    ledger = ModelLedger(store / "model-calls.jsonl")
    ledger.instrument(gemini.get_gemini_client(), role="chat")
    gemini.get_files_client = ledger.instrument_factory(
        gemini.get_files_client, role="video_tool", include_files=True)
    app = create_app(pat_id=manifest["patient_id"], chat_model=args.model,
                     chat_models={args.model: args.model})
    add_run_pages(app, store)
    app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False, threaded=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
