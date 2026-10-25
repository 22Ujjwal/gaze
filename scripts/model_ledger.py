"""Record Gemini calls without changing their inputs, outputs, or retry behavior.

Use ``ledger.instrument(client, role="perception")`` on an existing SDK client.
For TRACER's video tool, wrap its client factory with ``instrument_factory``.
The JSONL file contains full text I/O. Keep it outside Git for private inputs.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import mimetypes
import os
import re
import threading
import time
import uuid
import warnings
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


_LOCK = threading.RLock()
_SECRET_FIELDS = {
    "apikey", "authorization", "headers", "httpheaders", "password", "passwd",
    "secret", "clientsecret", "privatekey", "accesstoken", "refreshtoken",
    "idtoken", "cookie", "cookies", "setcookie", "credentials", "credential",
    "client", "httpclient", "asyncclient", "bearertoken", "authtoken",
    "xapikey", "xgoogapikey", "subscriptionkey",
}
_SECRET_TEXT = re.compile(
    r"AIza[0-9A-Za-z_-]{35}|\bAuthorization\s*[:=]\s*Bearer\s+[A-Za-z0-9._~+/=-]+|"
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}|"
    r"\b(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret)\s*[:=]\s*"
    r'''(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)|'''
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
    re.DOTALL | re.IGNORECASE,
)
_URL = re.compile(r'''(?:https?|gs)://[^\s<>"']+''')


def _field(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _safe_url(match: re.Match) -> str:
    try:
        url = urlsplit(match.group())
        query = [(k, "[REDACTED]" if _field(k) in _SECRET_FIELDS | {"key", "token", "signature"}
                  or k.lower().startswith("x-goog-") else v)
                 for k, v in parse_qsl(url.query, keep_blank_values=True)]
        # A URL may itself carry HTTP basic-auth credentials.
        host = url.netloc.rsplit("@", 1)[-1]
        return urlunsplit((url.scheme, host, url.path, urlencode(query), url.fragment))
    except ValueError:
        return "[INVALID URL]"


def _safe_text(value: str) -> str:
    return _URL.sub(_safe_url, _SECRET_TEXT.sub("[REDACTED]", value))


def _is_sdk_type(value: Any) -> bool:
    return type(value).__module__.startswith("google.genai.types") and hasattr(value, "model_dump")


def _byte_summary(value: bytes, mime_type: str | None = None) -> dict:
    return {"omitted": "binary_data", "size_bytes": len(value),
            "sha256": hashlib.sha256(value).hexdigest(), "mime_type": mime_type}


def _safe(value: Any, seen: set[int] | None = None) -> Any:
    """Serialize SDK models, never arbitrary object attributes or repr strings."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _safe_text(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return _byte_summary(bytes(value))
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return _safe(value.value)
    seen = seen if seen is not None else set()
    if id(value) in seen:
        return "[CIRCULAR]"
    seen.add(id(value))
    try:
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                key = str(key)
                normalized = _field(key)
                if normalized in _SECRET_FIELDS:
                    result[key] = "[REDACTED]"
                elif normalized in {"inlinedata", "blob"}:
                    blob = item.model_dump(mode="python", exclude_none=True) if _is_sdk_type(item) else item
                    if isinstance(blob, dict) and "data" in blob:
                        raw = blob["data"]
                        mime = blob.get("mime_type", blob.get("mimeType"))
                        if isinstance(raw, str):
                            try:
                                raw = base64.b64decode(raw, validate=True)
                            except (ValueError, TypeError):
                                raw = raw.encode("utf-8")
                        if isinstance(raw, (bytes, bytearray, memoryview)):
                            result[key] = _byte_summary(bytes(raw), _safe(mime))
                        else:
                            result[key] = {"omitted": "unrecognized_inline_data", "mime_type": _safe(mime)}
                    else:
                        result[key] = _safe(blob, seen)
                else:
                    result[key] = _safe(item, seen)
            return result
        if isinstance(value, (list, tuple)):
            return [_safe(item, seen) for item in value]
        # Google SDK request/response types are Pydantic models. The module
        # restriction prevents a client object with a similar method being dumped.
        if _is_sdk_type(value):
            return _safe(value.model_dump(mode="python", exclude_none=True), seen)
        return {"omitted": "unsupported_object", "type": type(value).__name__}
    finally:
        seen.remove(id(value))


def _media(value: Any) -> list[dict]:
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = _field(key)
            if (normalized in {"inlinedata", "blob"} and isinstance(item, dict)
                    and item.get("omitted") == "binary_data"):
                found.append({"transport": "inline", **item})
            elif normalized == "fileuri" and isinstance(item, str):
                found.append({"transport": "gcs_uri" if item.startswith("gs://") else "file_uri",
                              "uri": item, "mime_type": value.get("mime_type", value.get("mimeType"))})
            else:
                found.extend(_media(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_media(item))
    return found


def _attribute(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, dict) else getattr(value, name, None)


class ModelLedger:
    """Append call records to a private JSONL file, safe for concurrent threads.

    ``source_mapper`` optionally receives the *sanitized* request and returns
    metadata such as clip/source intervals and duration. These are annotations;
    without a mapper the ledger does not invent a video's duration or source.
    ``recording_errors`` counts write/serialization failures without replacing
    the SDK's return value or exception.
    """

    def __init__(self, ledger_path: str | Path,
                 source_mapper: Callable[[dict], dict | None] | None = None):
        self.path = Path(ledger_path).expanduser().resolve()
        self.source_mapper = source_mapper
        self.recording_errors = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)

    def instrument(self, client: Any, *, role: str) -> Any:
        """Wrap this client's ``models.generate_content`` and return the client."""
        with _LOCK:
            current = client.models.generate_content
            if getattr(current, "_model_ledger_owner", None) is self and getattr(current, "_model_ledger_role", None) == role:
                return client
            original = getattr(current, "_model_ledger_original", current)

            @functools.wraps(original)
            def generate_content(*args, **kwargs):
                started = datetime.now(timezone.utc).isoformat()
                clock = time.perf_counter()
                # Snapshot before calling: some SDKs normalize mutable inputs.
                request = self._snapshot(args, kwargs)
                response = None
                error = None
                try:
                    response = original(*args, **kwargs)
                    return response
                except Exception as exc:
                    error = exc
                    raise
                finally:
                    self._record(role, request, response, error, started, clock)

            generate_content._model_ledger_owner = self
            generate_content._model_ledger_role = role
            generate_content._model_ledger_original = original
            client.models.generate_content = generate_content
        return client

    def instrument_factory(self, factory: Callable, *, role: str, include_files: bool = False) -> Callable:
        """Return a client factory wrapper; the caller chooses where to install it."""
        @functools.wraps(factory)
        def wrapped(*args, **kwargs):
            client = self.instrument(factory(*args, **kwargs), role=role)
            if include_files:
                self.instrument_files(client, role=role)
            return client
        return wrapped

    def instrument_files(self, client: Any, *, role: str = "video_tool") -> Any:
        """Record Files upload/delete outcomes; never retry, delete, or poll.

        A completed delete means the API accepted the request. This wrapper
        does not independently verify remote erasure. File streams are not
        consumed to fingerprint them; local path uploads are hashed in chunks.
        """
        with _LOCK:
            for method_name in ("upload", "delete"):
                current = getattr(client.files, method_name)
                if (getattr(current, "_model_ledger_owner", None) is self
                        and getattr(current, "_model_ledger_role", None) == role):
                    continue
                original = getattr(current, "_model_ledger_original", current)
                setattr(client.files, method_name, self._file_wrapper(original, method_name, role))
        return client

    def _file_wrapper(self, original: Callable, method_name: str, role: str) -> Callable:
        @functools.wraps(original)
        def operation(*args, **kwargs):
            started = datetime.now(timezone.utc).isoformat()
            clock = time.perf_counter()
            request = self._file_snapshot(method_name, args, kwargs)
            response = None
            error = None
            try:
                response = original(*args, **kwargs)
                return response
            except Exception as exc:
                error = exc
                raise
            finally:
                self._record_file(method_name, role, request, response, error, started, clock)

        operation._model_ledger_owner = self
        operation._model_ledger_role = role
        operation._model_ledger_original = original
        return operation

    def _file_snapshot(self, method_name: str, args: tuple, kwargs: dict) -> dict:
        if method_name != "upload":
            return self._snapshot(args, kwargs)
        try:
            positional, parameters = list(args), dict(kwargs)
            file = parameters.get("file", positional[0] if positional else None)
            detail = {"omitted": "file_stream_not_read", "type": type(file).__name__}
            if isinstance(file, (str, Path)):
                path = Path(file).expanduser()
                detail = {"basename": _safe_text(path.name),
                          "mime_type": mimetypes.guess_type(path.name)[0]}
                try:
                    digest, size = hashlib.sha256(), 0
                    with path.open("rb") as handle:
                        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                            digest.update(chunk)
                            size += len(chunk)
                    detail.update(size_bytes=size, sha256=digest.hexdigest())
                except OSError as exc:
                    detail["fingerprint_error"] = type(exc).__name__
            elif isinstance(file, (bytes, bytearray, memoryview)):
                detail = _byte_summary(bytes(file))
            if "file" in parameters:
                parameters["file"] = detail
            elif positional:
                positional[0] = detail
            return self._snapshot(tuple(positional), parameters)
        except Exception as exc:
            self._failure(exc)
            return {"omitted": "file_request_serialization_failed"}

    def _record_file(self, method_name, role, request, response, error, started, clock) -> None:
        try:
            record = {
                "schema_version": 1, "call_id": uuid.uuid4().hex,
                "operation": f"files.{method_name}", "role": _safe(role),
                "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
                "latency_seconds": time.perf_counter() - clock,
                "status": "error" if error is not None else "success", "request": request,
                "api_accepted": error is None,
            }
            if error is not None:
                record["error"] = self._error(error)
            elif method_name == "upload":
                record["response"] = {name: _safe(_attribute(response, name))
                                      for name in ("name", "uri", "state")}
            else:
                record["deletion_verified"] = False
            self._annotate(record, request)
            self._write(record)
        except Exception as exc:
            self._failure(exc)

    @staticmethod
    def _error(error: Exception) -> dict:
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        return {"class": type(error).__name__, "status": status if isinstance(status, int) else None}

    def _annotate(self, record: dict, request: dict) -> None:
        if self.source_mapper:
            try:
                record["source"] = _safe(self.source_mapper(request))
            except Exception as exc:
                # A mapper that only recognizes model calls must not erase a
                # Files transaction or the underlying call's audit record.
                record["source_error"] = {"class": type(exc).__name__}
                self._failure(exc)

    def _write(self, record: dict) -> None:
        encoded = (json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
        with _LOCK:
            with self.path.open("ab") as handle:
                handle.write(encoded)

    def _failure(self, exc: Exception) -> None:
        with _LOCK:
            self.recording_errors += 1
        try:
            warnings.warn(f"Model ledger recording failed ({type(exc).__name__}); SDK behavior preserved.",
                          RuntimeWarning, stacklevel=2)
        except Exception:
            # Even a caller's warnings-as-errors policy must not replace the
            # SDK result/exception. The counter remains available to inspect.
            pass

    def _snapshot(self, args: tuple, kwargs: dict) -> dict:
        try:
            return _safe({"args": args, "kwargs": kwargs})
        except Exception as exc:
            self._failure(exc)
            return {"omitted": "request_serialization_failed"}

    def _record(self, role, request, response, error, started, clock) -> None:
        try:
            media = _media(request)
            parameters = request.get("kwargs", {})
            positional = request.get("args", [])
            record = {
                "schema_version": 1, "call_id": uuid.uuid4().hex,
                "operation": "models.generate_content", "role": _safe(role),
                "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
                "latency_seconds": time.perf_counter() - clock,
                "model_requested": parameters.get("model", positional[0] if positional else None),
                "model_served": _safe(_attribute(response, "model_version") or _attribute(response, "model")),
                "status": "error" if error is not None else "success",
                "transport": sorted({item["transport"] for item in media}) or ["text"],
                "media": media, "request": request,
                "response": _safe(response) if error is None else None,
                "usage_metadata": _safe(_attribute(response, "usage_metadata")),
            }
            if error is not None:
                record["error"] = self._error(error)
            self._annotate(record, request)
            self._write(record)
        except Exception as exc:
            self._failure(exc)


def install(ledger_path: str | Path, role: str,
            source_mapper: Callable[[dict], dict | None] | None = None) -> ModelLedger:
    """Instrument TRACER's existing main Gemini client; make no API request."""
    from tracer.backends.gemini import get_gemini_client
    ledger = ModelLedger(ledger_path, source_mapper=source_mapper)
    ledger.instrument(get_gemini_client(), role=role)
    return ledger
