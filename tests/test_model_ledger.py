"""Offline tests: no Gemini credentials, package, or network needed."""
import base64
import hashlib
import io
import json
import stat
import tempfile
import unittest
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.model_ledger import ModelLedger


class FakeSDK:
    __module__ = "google.genai.types"

    def __init__(self, **fields):
        self.__dict__.update(fields)

    def model_dump(self, **kwargs):
        return self.__dict__.copy()


class FakeModels:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def generate_content(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error:
            raise self.error
        return self.response


class FakeFiles:
    def __init__(self):
        self.calls = []
        self.error = None
        self.upload_response = FakeSDK(name="files/test", uri="https://example.com/files/test", state="ACTIVE")
        self.delete_response = object()

    def upload(self, *args, **kwargs):
        self.calls.append(("upload", args, kwargs))
        if self.error:
            raise self.error
        return self.upload_response

    def delete(self, *args, **kwargs):
        self.calls.append(("delete", args, kwargs))
        if self.error:
            raise self.error
        return self.delete_response


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "calls.jsonl"

    def read(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_call_preserved_and_full_usage_response_recorded(self):
        usage = FakeSDK(prompt_token_count=21, candidates_token_count=7,
                        cached_content_token_count=8, thoughts_token_count=3, total_token_count=31)
        response = FakeSDK(model_version="gemini-4-argon-version", usage_metadata=usage,
                           candidates=[{"content": {"parts": [{"text": "Visible hand movement"}]}}])
        models = FakeModels(response)
        client = SimpleNamespace(models=models)
        ledger = ModelLedger(self.path)
        self.assertIs(ledger.instrument(client, role="chat"), client)
        config = {"cached_content": "cachedContents/test", "temperature": 0.5}
        result = client.models.generate_content(model="gemini-4-argon", contents="What happened?", config=config)
        self.assertIs(result, response)
        self.assertIs(models.calls[0][1]["config"], config)
        row, = self.read()
        self.assertEqual(row["model_served"], "gemini-4-argon-version")
        self.assertEqual(row["request"]["kwargs"]["config"], config)
        self.assertEqual(row["usage_metadata"]["total_token_count"], 31)
        self.assertEqual(row["usage_metadata"]["cached_content_token_count"], 8)
        self.assertEqual(row["response"]["candidates"][0]["content"]["parts"][0]["text"], "Visible hand movement")
        self.assertEqual(row["transport"], ["text"])
        self.assertGreaterEqual(row["latency_seconds"], 0)
        self.assertTrue(row["started_at"].endswith("+00:00"))
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_inline_video_omits_bytes_including_base64_form(self):
        content = b"private video bytes"
        for data in (content, base64.b64encode(content).decode()):
            client = SimpleNamespace(models=FakeModels(FakeSDK(text="Done")))
            ledger = ModelLedger(self.path, source_mapper=lambda request: {"start_seconds": 60, "end_seconds": 120})
            ledger.instrument(client, role="perception")
            part = FakeSDK(inline_data=FakeSDK(data=data, mime_type="video/mp4"))
            client.models.generate_content(model="gemini-4-argon", contents=[part])
        for row in self.read():
            media, = row["media"]
            self.assertEqual(media["size_bytes"], len(content))
            self.assertEqual(media["sha256"], hashlib.sha256(content).hexdigest())
            self.assertEqual(media["mime_type"], "video/mp4")
            self.assertEqual(row["transport"], ["inline"])
            self.assertEqual(row["source"]["end_seconds"], 120)
        self.assertNotIn(content.decode(), self.path.read_text())
        self.assertNotIn(base64.b64encode(content).decode(), self.path.read_text())

    def test_thought_signature_is_hashed_but_not_counted_as_media(self):
        signature = b"opaque Gemini thought signature"
        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Done")))
        ModelLedger(self.path).instrument(client, role="chat")
        part = FakeSDK(text="Prior model turn", thought_signature=signature)
        client.models.generate_content(model="gemini-4-argon", contents=[part])
        client.models.generate_content(model="gemini-4-argon", contents=[part,
            FakeSDK(inline_data=FakeSDK(data=b"actual clip", mime_type="video/mp4"))])
        text_only, with_video = self.read()
        self.assertEqual(text_only["media"], [])
        self.assertEqual(text_only["transport"], ["text"])
        stored = text_only["request"]["kwargs"]["contents"][0]["thought_signature"]
        self.assertEqual(stored["sha256"], hashlib.sha256(signature).hexdigest())
        self.assertEqual(stored["size_bytes"], len(signature))
        self.assertEqual(len(with_video["media"]), 1)
        self.assertEqual(with_video["media"][0]["size_bytes"], len(b"actual clip"))
        self.assertEqual(with_video["media"][0]["mime_type"], "video/mp4")
        self.assertNotIn(signature.decode(), self.path.read_text())

    def test_headers_credentials_clients_and_secret_urls_redacted(self):
        class DangerousClient:
            def __repr__(self):
                raise AssertionError("must not stringify client")

        client = SimpleNamespace(models=FakeModels(FakeSDK(text="AIza" + "x" * 35)))
        ModelLedger(self.path).instrument(client, role="video_tool")
        client.models.generate_content(model="gemini-4-argon", contents=[
            {"file_data": {"file_uri": "https://user:password@example.com/file?key=hidden&foo=ok", "mime_type": "video/mp4"}},
            {"file_data": {"file_uri": "gs://bucket/clip.mp4"}},
        ], config={"http_options": {"headers": {"Authorization": "Bearer secret"}},
                   "api_key": "secret-key", "client": DangerousClient(), "other": DangerousClient()})
        text = self.path.read_text()
        for secret in ("secret-key", "Bearer secret", "user:password", "=hidden", "AIza" + "x" * 35):
            self.assertNotIn(secret, text)
        row, = self.read()
        self.assertEqual(row["transport"], ["file_uri", "gcs_uri"])
        self.assertEqual(row["request"]["kwargs"]["config"]["client"], "[REDACTED]")
        self.assertEqual(row["request"]["kwargs"]["config"]["http_options"]["headers"], "[REDACTED]")

    def test_error_is_same_exception_and_no_secret_error_message_saved(self):
        error = RuntimeError("Secret request URL: key=never-log-this")
        error.status_code = 429
        models = FakeModels(error=error)
        client = SimpleNamespace(models=models)
        ModelLedger(self.path).instrument(client, role="chat")
        with self.assertRaises(RuntimeError) as caught:
            client.models.generate_content(model="gemini-4-argon", contents="hello")
        self.assertIs(caught.exception, error)
        self.assertEqual(len(models.calls), 1)
        row, = self.read()
        self.assertEqual(row["error"], {"class": "RuntimeError", "status": 429})
        self.assertIsNone(row["response"])
        self.assertNotIn("never-log-this", self.path.read_text())

    def test_thread_safe_and_reinstrumentation_does_not_duplicate(self):
        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Done")))
        ledger = ModelLedger(self.path)
        ledger.instrument(client, role="chat")
        ledger.instrument(client, role="chat")
        ledger.instrument(client, role="report")
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda index: client.models.generate_content(model="gemini-4-argon", contents=str(index)), range(50)))
        rows = self.read()
        self.assertEqual(len(rows), 50)
        self.assertEqual(len({row["call_id"] for row in rows}), 50)
        self.assertEqual({row["role"] for row in rows}, {"report"})

    def test_client_factory_passes_arguments_and_wraps_nested_calls(self):
        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Done")))
        seen = []

        def factory(*args, **kwargs):
            seen.append((args, kwargs))
            return client

        ledger = ModelLedger(self.path)
        wrapped = ledger.instrument_factory(factory, role="video_tool")
        self.assertIs(wrapped("abc", setting=True), client)
        client.models.generate_content(model="gemini-4-argon", contents="look")
        self.assertEqual(seen, [(("abc",), {"setting": True})])
        self.assertEqual(self.read()[0]["role"], "video_tool")

    def test_sequential_stages_and_new_recorder_unwrap_the_singleton(self):
        models = FakeModels(FakeSDK(text="Done"))
        client = SimpleNamespace(models=models)
        ledger = ModelLedger(self.path)
        for role in ("perception", "report", "chat"):
            ledger.instrument(client, role=role)
            client.models.generate_content(model="gemini-4-argon", contents=role)
        other_path = self.path.with_name("other.jsonl")
        ModelLedger(other_path).instrument(client, role="video_tool")
        client.models.generate_content(model="gemini-4-argon", contents="video")
        self.assertEqual([row["role"] for row in self.read()], ["perception", "report", "chat"])
        self.assertEqual(len(other_path.read_text().splitlines()), 1)
        self.assertEqual(json.loads(other_path.read_text())["role"], "video_tool")
        self.assertEqual(len(models.calls), 4)

    def test_redaction_keeps_clinical_text_and_session_data(self):
        clinical = {"session": {"treatment": "dialysis", "duration_minutes": 180},
                    "text": "She was the bearer of bad news. The patient's key symptoms are cough and fever. "
                            "No shortness of breath; 5 mg morphine at 08:37, SpO2 98%."}
        client = SimpleNamespace(models=FakeModels(FakeSDK(text=clinical["text"])))
        ModelLedger(self.path).instrument(client, role="report")
        client.models.generate_content(model="gemini-4-argon", contents=clinical)
        row, = self.read()
        self.assertEqual(row["request"]["kwargs"]["contents"], clinical)
        self.assertEqual(row["response"]["text"], clinical["text"])

    def test_embedded_credentials_redacted_without_dumping_arbitrary_objects(self):
        class DangerousObject:
            def model_dump(self, **kwargs):
                raise AssertionError("arbitrary model_dump must not be called")

        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Done")))
        ledger = ModelLedger(self.path)
        ledger.instrument(client, role="chat")
        client.models.generate_content(model="gemini-4-argon", contents=[
            "Request to https://user:secret@example.com/path?key=url-secret&foo=ok returned.",
            'api_key="assigned-secret"; Authorization: Bearer short-secret',
            {"inline_data": DangerousObject(), "session": DangerousObject()},
        ])
        text = self.path.read_text()
        for secret in ("user:secret", "url-secret", "assigned-secret", "short-secret"):
            self.assertNotIn(secret, text)
        self.assertEqual(ledger.recording_errors, 0)
        self.assertEqual(self.read()[0]["request"]["kwargs"]["contents"][2]["inline_data"]["omitted"],
                         "unsupported_object")

    def test_file_upload_and_delete_record_metadata_without_extra_actions(self):
        clip = self.path.with_name("clip.mp4")
        raw = b"synthetic-video-bytes"
        clip.write_bytes(raw)
        files = FakeFiles()
        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Seen")), files=files)
        ledger = ModelLedger(self.path, source_mapper=lambda request: {"start_seconds": 60, "end_seconds": 120})
        ledger.instrument_files(client)
        ledger.instrument_files(client)
        config = {"mime_type": "video/mp4", "http_options": {"headers": {"x-goog-api-key": "secret"}}}
        self.assertIs(client.files.upload(file=clip, config=config), files.upload_response)
        self.assertIs(client.files.delete(name="files/test"), files.delete_response)
        self.assertEqual([call[0] for call in files.calls], ["upload", "delete"])
        self.assertIs(files.calls[0][2]["file"], clip)
        self.assertIs(files.calls[0][2]["config"], config)
        upload, delete = self.read()
        detail = upload["request"]["kwargs"]["file"]
        self.assertEqual(detail["basename"], "clip.mp4")
        self.assertEqual(detail["size_bytes"], len(raw))
        self.assertEqual(detail["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(upload["operation"], "files.upload")
        self.assertEqual(upload["response"]["name"], "files/test")
        self.assertEqual(upload["response"]["state"], "ACTIVE")
        self.assertTrue(upload["api_accepted"])
        self.assertEqual(delete["operation"], "files.delete")
        self.assertTrue(delete["api_accepted"])
        self.assertFalse(delete["deletion_verified"])
        self.assertEqual(delete["request"]["kwargs"]["name"], "files/test")
        self.assertNotIn(raw.decode(), self.path.read_text())
        self.assertNotIn(str(clip.parent), self.path.read_text())

    def test_file_errors_preserve_exception_and_do_not_retry_or_delete(self):
        files = FakeFiles()
        error = RuntimeError("secret API key in error")
        error.code = 503
        files.error = error
        client = SimpleNamespace(files=files)
        ModelLedger(self.path).instrument_files(client)
        for method, kwargs in ((client.files.upload, {"file": self.path.with_name("absent.mp4")}),
                               (client.files.delete, {"name": "files/test"})):
            with self.assertRaises(RuntimeError) as caught:
                method(**kwargs)
            self.assertIs(caught.exception, error)
        self.assertEqual(len(files.calls), 2)
        for record in self.read():
            self.assertFalse(record["api_accepted"])
            self.assertEqual(record["error"], {"class": "RuntimeError", "status": 503})
        self.assertNotIn("secret API key in error", self.path.read_text())

    def test_factory_files_opt_in_and_stream_is_not_consumed(self):
        class NoRead(io.BytesIO):
            def read(self, *args):
                raise AssertionError("ledger must not consume stream")

        files = FakeFiles()
        client = SimpleNamespace(models=FakeModels(FakeSDK(text="Seen")), files=files)
        ledger = ModelLedger(self.path)
        factory = ledger.instrument_factory(lambda: client, role="video_tool", include_files=True)
        self.assertIs(factory(), client)
        stream = NoRead(b"do not read")
        stream.seek(3)
        client.files.upload(file=stream)
        client.models.generate_content(model="gemini-4-argon", contents="look")
        self.assertEqual(stream.tell(), 3)
        rows = self.read()
        self.assertEqual([row["operation"] for row in rows], ["files.upload", "models.generate_content"])
        self.assertEqual(rows[0]["request"]["kwargs"]["file"]["omitted"], "file_stream_not_read")
        self.assertEqual({row["role"] for row in rows}, {"video_tool"})

    def test_source_mapper_error_keeps_call_record(self):
        def mapper(request):
            raise KeyError("secret lookup")

        files = FakeFiles()
        client = SimpleNamespace(files=files)
        ledger = ModelLedger(self.path, source_mapper=mapper)
        ledger.instrument_files(client)
        with self.assertWarns(RuntimeWarning):
            self.assertIs(client.files.delete(name="files/test"), files.delete_response)
        row, = self.read()
        self.assertTrue(row["api_accepted"])
        self.assertEqual(row["source_error"], {"class": "KeyError"})
        self.assertNotIn("secret lookup", self.path.read_text())

    def test_disk_failure_does_not_replace_sdk_result_or_exception(self):
        response = FakeSDK(text="Done")
        models = FakeModels(response)
        client = SimpleNamespace(models=models)
        ledger = ModelLedger(self.path)
        ledger.instrument(client, role="chat")
        with patch.object(Path, "open", side_effect=OSError("contains-secret")):
            with self.assertWarnsRegex(RuntimeWarning, "OSError") as warning:
                self.assertIs(client.models.generate_content(model="gemini-4-argon", contents="look"), response)
            self.assertNotIn("contains-secret", str(warning.warning))
            models.error = ValueError("original")
            with self.assertWarns(RuntimeWarning), self.assertRaises(ValueError) as caught:
                client.models.generate_content(model="gemini-4-argon", contents="look")
            self.assertIs(caught.exception, models.error)
        self.assertEqual(ledger.recording_errors, 2)

    def test_warning_as_error_policy_does_not_change_return_value(self):
        response = FakeSDK(text="Done")
        client = SimpleNamespace(models=FakeModels(response))
        ledger = ModelLedger(self.path)
        ledger.instrument(client, role="chat")
        with warnings.catch_warnings(), patch.object(Path, "open", side_effect=OSError("secret")):
            warnings.simplefilter("error")
            self.assertIs(client.models.generate_content(model="gemini-4-argon"), response)
        self.assertEqual(ledger.recording_errors, 1)

    def test_real_sdk_types_serialize_without_network(self):
        try:
            from google.genai import types
        except ImportError:
            self.skipTest("optional google-genai SDK is not installed")
        response = types.GenerateContentResponse(
            model_version="gemini-4-argon", usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10, total_token_count=12),
            candidates=[types.Candidate(content=types.Content(parts=[types.Part(text="Seen")]))])
        client = SimpleNamespace(models=FakeModels(response))
        ModelLedger(self.path).instrument(client, role="perception")
        client.models.generate_content(
            model="gemini-4-argon",
            contents=types.Content(parts=[types.Part.from_bytes(data=b"sample", mime_type="video/mp4")]),
            config=types.GenerateContentConfig(system_instruction="Observe", temperature=0.2))
        row, = self.read()
        self.assertEqual(row["media"][0]["size_bytes"], 6)
        self.assertEqual(row["request"]["kwargs"]["config"]["system_instruction"], "Observe")
        self.assertEqual(row["response"]["candidates"][0]["content"]["parts"][0]["text"], "Seen")


if __name__ == "__main__":
    unittest.main()
