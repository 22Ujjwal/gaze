"""Whole-file transport, context limits, failure cleanup, and saved-run tests."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai import types
from google.genai.errors import ClientError

from scripts import analyze_full_video as full


class FakeFiles:
    def __init__(self, *, processing_failed=False, delete_failed=False):
        self.uploaded = []
        self.deleted = []
        self.processing_failed = processing_failed
        self.delete_failed = delete_failed

    def upload(self, *, file, config):
        self.uploaded.append((Path(file), Path(file).read_bytes(), config))
        return types.File(name="files/test-video", uri="https://example.test/files/test-video",
                          state="FAILED" if self.processing_failed else "ACTIVE")

    def delete(self, *, name):
        self.deleted.append(name)
        if self.delete_failed:
            raise RuntimeError("secret must not appear in result")


class FakeModels:
    def __init__(self, *, count=1024, fail=False, finish_reason="STOP", usage=True):
        self.count, self.fail, self.finish_reason, self.usage = count, fail, finish_reason, usage
        self.count_calls = []
        self.calls = []

    def count_tokens(self, **kwargs):
        self.count_calls.append(kwargs)
        return types.CountTokensResponse(total_tokens=self.count)

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("do not save this exception body")
        return types.GenerateContentResponse(
            model_version="gemini-4-argon-test-version",
            candidates=[types.Candidate(finish_reason=self.finish_reason,
                content=types.Content(parts=[types.Part(text="00:00: A fictional scene begins.")]))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=1024, candidates_token_count=12,
                thoughts_token_count=50, total_token_count=1086,
            ) if self.usage else None,
        )


class FullVideoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.video = self.root / "source.mp4"
        self.source_bytes = b"whole audiovisual source including final partial minute"
        self.video.write_bytes(self.source_bytes)
        self.out = self.root / "run"
        self.inspect = patch.object(full, "inspect_media", return_value={
            "duration_seconds": 219.0, "has_audio": True})
        self.inspect.start()
        self.addCleanup(self.inspect.stop)

    def client(self, *, models=None, files=None):
        return SimpleNamespace(models=models or FakeModels(), files=files or FakeFiles(), close=Mock())

    def run_video(self, client=None, **kwargs):
        client = client or self.client()
        return full.analyze_full_video(self.video, self.out, media_kind="fictional",
                                       client_factory=lambda: client, **kwargs)

    def test_one_whole_file_with_audio_and_no_offsets(self):
        client = self.client()
        result = self.run_video(client)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(client.files.uploaded[0][1], self.source_bytes)
        self.assertEqual(len(client.files.uploaded), 1)
        self.assertEqual(len(client.models.calls), 1)
        request = client.models.calls[0]
        self.assertEqual(request["model"], full.MODEL)
        video_part = request["contents"][0]
        self.assertEqual(video_part.video_metadata.fps, 1)
        self.assertIsNone(video_part.video_metadata.start_offset)
        self.assertIsNone(video_part.video_metadata.end_offset)
        self.assertIsNone(video_part.media_processing)  # Documented STATIC default.
        self.assertEqual(client.models.count_calls[0]["contents"], request["contents"])
        self.assertEqual(request["config"].media_resolution.value, "MEDIA_RESOLUTION_MEDIUM")
        self.assertFalse(request["config"].automatic_continuation)
        self.assertEqual(request["config"].max_output_tokens, 8192)
        self.assertEqual(result["source"]["end_seconds"], 219)
        self.assertTrue(result["source"]["has_audio"])
        self.assertFalse(result["source"]["transcoded"])
        self.assertEqual(result["source"]["sha256"], hashlib.sha256(self.source_bytes).hexdigest())
        self.assertEqual(result["usage_metadata"]["total_token_count"], 1086)
        self.assertEqual(result["model_served"], "gemini-4-argon-test-version")
        self.assertEqual(client.files.deleted, ["files/test-video"])
        self.assertEqual(result["file_cleanup"], {"attempted": True, "api_accepted": True,
                                                "deletion_verified": False})
        records = [json.loads(line) for line in (self.out / "model-calls.jsonl").read_text().splitlines()]
        self.assertEqual([r["operation"] for r in records],
                         ["files.upload", "models.generate_content", "files.delete"])
        self.assertEqual(records[1]["source"]["duration_seconds"], 219)
        self.assertEqual(result["recording_errors"], 0)
        client.close.assert_called_once()

    def test_stale_output_rejected_before_client_or_upload(self):
        self.out.mkdir()
        (self.out / "result.json").write_text("old run")
        factory = Mock()
        with self.assertRaisesRegex(ValueError, "Output already exists"):
            full.analyze_full_video(self.video, self.out, media_kind="fictional", client_factory=factory)
        factory.assert_not_called()
        self.assertEqual((self.out / "result.json").read_text(), "old run")

    def test_real_patient_scope_rejected_before_client(self):
        factory = Mock()
        with self.assertRaisesRegex(ValueError, "fictional/synthetic"):
            full.analyze_full_video(self.video, self.out, media_kind="patient", client_factory=factory)
        factory.assert_not_called()

    def test_context_guard_prevents_generation_and_deletes_upload(self):
        client = self.client(models=FakeModels(count=full.CONTEXT_TOKENS))
        with self.assertRaisesRegex(ValueError, "context window"):
            self.run_video(client)
        self.assertEqual(client.models.calls, [])
        self.assertEqual(client.files.deleted, ["files/test-video"])
        result = json.loads((self.out / "result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["input_token_preflight"], full.CONTEXT_TOKENS)

    def test_model_failure_preserves_ledger_and_deletes_upload(self):
        client = self.client(models=FakeModels(fail=True))
        with self.assertRaisesRegex(RuntimeError, "do not save"):
            self.run_video(client)
        result_text = (self.out / "result.json").read_text()
        self.assertNotIn("do not save", result_text)
        self.assertEqual(json.loads(result_text)["status"], "failed")
        self.assertEqual(client.files.deleted, ["files/test-video"])
        records = [json.loads(line) for line in (self.out / "model-calls.jsonl").read_text().splitlines()]
        self.assertEqual(records[1]["status"], "error")

    def test_processing_failure_still_deletes_known_upload(self):
        client = self.client(files=FakeFiles(processing_failed=True))
        with self.assertRaisesRegex(RuntimeError, "processing failed"):
            self.run_video(client)
        self.assertEqual(client.models.calls, [])
        self.assertEqual(client.files.deleted, ["files/test-video"])

    def test_cleanup_failure_is_visible_without_losing_result(self):
        result = self.run_video(self.client(files=FakeFiles(delete_failed=True)))
        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["file_cleanup"]["api_accepted"])
        self.assertEqual(result["file_cleanup"]["error"]["class"], "RuntimeError")
        self.assertNotIn("secret must not", (self.out / "result.json").read_text())

    def test_output_cap_is_incomplete_and_missing_usage_unknown(self):
        result = self.run_video(self.client(models=FakeModels(finish_reason="MAX_TOKENS", usage=False)))
        self.assertEqual(result["status"], "incomplete")
        self.assertIsNone(result["usage_metadata"])
        self.assertIsNone(result["cost_usd"])

    def test_agentic_option_records_mode_without_static_fps(self):
        client = self.client()
        result = self.run_video(client, processing="agentic")
        part = client.models.calls[0]["contents"][0]
        self.assertEqual(part.media_processing.value, "AGENTIC")
        self.assertIsNone(part.video_metadata)
        self.assertIsNone(result["settings"]["fps"])
        # Requesting agentic mode is not evidence that navigation happened.
        self.assertEqual(result["navigation_parts_returned"], 0)

    def test_invalid_budgets_never_initialize_client(self):
        for kwargs in ({"fps": 0}, {"max_output_tokens": 32769},
                       {"processing": "agentic", "fps": 5}, {"upload_timeout_seconds": float("nan")}):
            with self.subTest(kwargs=kwargs):
                factory = Mock()
                with self.assertRaises(ValueError):
                    full.analyze_full_video(self.video, self.out, media_kind="synthetic",
                                           client_factory=factory, **kwargs)
                factory.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_provider_error_message_is_bounded_and_secrets_redacted(self):
        secret = "AIza" + "a" * 35
        error = ClientError(400, {"error": {"message":
            f"Invalid media parameter. api_key={secret} https://example.test/?key={secret} " + "x" * 2500}})
        detail = full._error(error)
        self.assertIn("Invalid media parameter", detail["message"])
        self.assertNotIn(secret, detail["message"])
        self.assertLessEqual(len(detail["message"]), 2000)

    def test_original_summary_prompt_is_unchanged_without_question(self):
        client = self.client()
        result = self.run_video(client)
        expected = full.PROMPT.format(kind="fictional", duration=219.0)
        self.assertEqual(client.models.calls[0]["contents"][1].text, expected)
        self.assertEqual((self.out / "prompt.txt").read_text(), expected)
        self.assertIsNone(result["question"])

    def test_question_and_actual_prompt_are_saved_and_sent(self):
        client = self.client()
        question = "  What changes after the person opens the door?  "
        result = self.run_video(client, question=question)
        prompt = client.models.calls[0]["contents"][1].text
        self.assertIn(question.strip(), prompt)
        self.assertIn("MM:SS", prompt)
        self.assertIn("If it cannot be answered", prompt)
        self.assertNotIn("at most 12 chronological events", prompt)
        self.assertEqual(result["question"], question.strip())
        self.assertEqual((self.out / "prompt.txt").read_text(), prompt)
        self.assertEqual(json.loads((self.out / "result.json").read_text())["question"], question.strip())

    def test_invalid_questions_rejected_before_client_or_upload(self):
        for question in ("", "  ", "x" * 2001, 42):
            with self.subTest(question_type=type(question).__name__):
                factory = Mock()
                with self.assertRaisesRegex(ValueError, "at most 2000"):
                    full.analyze_full_video(self.video, self.out, media_kind="general",
                                           question=question, client_factory=factory)
                factory.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_general_video_does_not_inherit_fictional_or_clinical_context(self):
        client = self.client()
        result = full.analyze_full_video(self.video, self.out, media_kind="general",
            question="x" * 2000, client_factory=lambda: client)
        prompt = client.models.calls[0]["contents"][1].text
        self.assertEqual(result["media_kind"], "general")
        self.assertFalse(result["clinical_data_supplied"])
        self.assertIn("Do not assume it is fictional, edited, continuous, or a clinical recording", prompt)
        self.assertNotIn("Treat it as edited demonstration footage", prompt)
        self.assertIn("Distinguish visible actions from audible statements", prompt)
        self.assertIn("Do not invent off-screen events or medical records", prompt)

    def test_progress_stages_match_operations_and_callback_errors_stay_visible(self):
        client = self.client()
        stages = []

        def callback(stage):
            stages.append(stage)
            if stage in {"uploading", "cleanup"}:
                raise RuntimeError("callback detail must not be logged")

        result = self.run_video(client, on_progress=callback)
        self.assertEqual(stages, ["validating", "uploading", "processing", "counting", "generating", "cleanup"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(client.files.deleted, ["files/test-video"])
        self.assertEqual([e["phase"] for e in result["progress_callback_errors"]], ["uploading", "cleanup"])
        saved = (self.out / "result.json").read_text()
        self.assertNotIn("callback detail", saved)
        self.assertEqual(json.loads(saved)["progress_callback_errors"], result["progress_callback_errors"])

    def test_callback_failure_cannot_replace_model_failure_or_skip_cleanup(self):
        client = self.client(models=FakeModels(fail=True))
        callback = Mock(side_effect=ValueError("broken progress consumer"))
        with self.assertRaisesRegex(RuntimeError, "do not save this exception body"):
            self.run_video(client, on_progress=callback)
        self.assertEqual(client.files.deleted, ["files/test-video"])
        saved = json.loads((self.out / "result.json").read_text())
        self.assertEqual(saved["error"]["class"], "RuntimeError")
        self.assertEqual(len(saved["progress_callback_errors"]), 6)
        self.assertEqual(saved["progress_callback_errors"][-1]["phase"], "cleanup")


if __name__ == "__main__":
    unittest.main()
