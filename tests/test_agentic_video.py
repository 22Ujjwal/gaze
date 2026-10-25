"""Interactions requests, evidence persistence and uncertain-job cleanup."""
import json
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from google import genai
from google.genai import types
from google.genai.errors import ClientError
from google.genai._gaos.types.interactions import CreateModelInteraction, Interaction

from scripts import agentic_video as agentic


def response(status="completed", **extra):
    return {"id": "interaction-test", "model": "gemini-4-argon", "status": status,
            "steps": [{"type": "processing_call", "id": "p1"},
                      {"type": "processing_result", "call_id": "p1"},
                      {"type": "model_output", "content": [{"type": "text", "text": "00:00 Red."}]}],
            "usage": {"total_input_tokens": 10, "total_output_tokens": 3,
                      "total_thought_tokens": 2, "total_tokens": 15}, **extra}


class AgenticVideoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root / "video.mp4"
        self.video.write_bytes(b"full synthetic recording")
        self.out = self.root / "run"
        probe = patch.object(agentic, "inspect_media", return_value={"duration_seconds": 6, "has_audio": False})
        probe.start()
        self.addCleanup(probe.stop)

    def client(self, initial=None, subsequent=None):
        files = SimpleNamespace(upload=Mock(return_value=types.File(
            name="files/example", uri="https://generativelanguage.googleapis.com/v1beta/files/example",
            state="ACTIVE")), delete=Mock())
        files.upload._model_ledger_original = files.upload
        files.delete._model_ledger_original = files.delete
        interactions = SimpleNamespace(create=Mock(return_value=initial or response()),
            get=Mock(side_effect=subsequent or []), cancel=Mock(return_value=response("cancelled")), delete=Mock())
        return SimpleNamespace(files=files, interactions=interactions, close=Mock())

    def run_video(self, client=None, **kwargs):
        return agentic.analyze_agentic_video(self.video, self.out, media_kind="synthetic",
            poll_seconds=0, client_factory=lambda: client or self.client(), **kwargs)

    def test_schema_and_single_create(self):
        client = self.client()
        agentic.create_video_interaction(client, video_uri="https://example.test/video.mp4",
            mime_type="video/mp4", prompt="Describe this video.")
        request = dict(client.interactions.create.call_args.kwargs)
        self.assertEqual(request.pop("timeout"), 60)
        CreateModelInteraction.model_validate(request)
        self.assertEqual(request["model"], "gemini-4-argon")
        self.assertTrue(request["background"] and request["store"])
        self.assertEqual(request["input"][0]["processing"], "agentic")
        self.assertNotIn("fps", request["input"][0])
        self.assertEqual(request["generation_config"]["max_output_tokens"], 8192)
        client.interactions.create.assert_called_once()

    def test_sdk_create_503_is_not_retried(self):
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(503, json={"error": {"code": 503, "message": "Unavailable"}})
        transport = httpx.Client(transport=httpx.MockTransport(handler))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test-key"}), patch.object(
                agentic.genai, "Client", wraps=genai.Client) as factory:
            # Same factory configuration, with a local transport injected.
            original = factory._mock_wraps
            def build(**kw):
                kw["http_options"].httpx_client = transport
                return original(**kw)
            factory.side_effect = build
            client = agentic.create_client()
        try:
            with self.assertRaises(Exception):
                agentic.create_video_interaction(client, video_uri="https://example.test/video.mp4",
                    mime_type="video/mp4", prompt="Describe this video.")
        finally:
            client.close()
        self.assertEqual(len(calls), 1)

    def test_complete_saves_full_steps_usage_and_cleans_both_resources(self):
        client = self.client()
        result = self.run_video(client, question="Which color appears first?")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["navigation_calls"], 1)
        self.assertEqual(result["usage"]["total_tokens"], 15)
        self.assertEqual(json.loads((self.out / "interaction.json").read_text())["steps"], response()["steps"])
        self.assertEqual((self.out / "analysis.md").read_text(), "00:00 Red.")
        self.assertIn("Which color appears first?", (self.out / "prompt.txt").read_text())
        self.assertEqual(result["source"]["duration_seconds"], 6)
        self.assertFalse(result["source"]["trimmed"])
        client.interactions.delete.assert_called_once_with(id="interaction-test", timeout=60)
        client.files.delete._model_ledger_original.assert_called_once_with(name="files/example")
        client.close.assert_called_once()

    def test_queued_and_in_progress_are_polled_not_resubmitted(self):
        client = self.client(response("queued"), [response("in_progress"), response()])
        self.run_video(client)
        client.interactions.create.assert_called_once()
        self.assertEqual(client.interactions.get.call_count, 2)

    def test_multi_hop_text_and_sdk_model_dump(self):
        raw = response()
        raw["steps"].append({"type": "model_output", "content": [{"type": "text", "text": "00:02 Blue."}]})
        normalized = agentic.normalize_interaction(Interaction.model_validate(raw))
        self.assertEqual(normalized["output_text"], "00:00 Red.\n00:02 Blue.")

    def test_stale_directory_and_invalid_question_before_client(self):
        self.out.mkdir()
        factory = Mock()
        with self.assertRaises(ValueError):
            agentic.analyze_agentic_video(self.video, self.out, media_kind="synthetic", client_factory=factory)
        self.out.rmdir()
        with self.assertRaises(ValueError):
            agentic.analyze_agentic_video(self.video, self.out, media_kind="synthetic",
                                          question="x" * 2001, client_factory=factory)
        factory.assert_not_called()

    def test_definitive_create_rejection_cleans_upload(self):
        client = self.client()
        client.interactions.create.side_effect = ClientError(400, {"error": {"message": "Invalid processing"}})
        with self.assertRaises(ClientError):
            self.run_video(client)
        result = json.loads((self.out / "result.json").read_text())
        self.assertFalse(result["create_outcome_unknown"])
        self.assertIn("Invalid processing", result["error"]["message"])
        client.files.delete._model_ledger_original.assert_called_once()

    def test_uncertain_create_is_not_retried_or_input_deleted(self):
        client = self.client()
        client.interactions.create.side_effect = TimeoutError("Do not save arbitrary exception text")
        with self.assertRaises(TimeoutError):
            self.run_video(client)
        result = json.loads((self.out / "result.json").read_text())
        self.assertTrue(result["create_outcome_unknown"])
        self.assertEqual(result["file_cleanup"]["file_name"], "files/example")
        self.assertNotIn("arbitrary", (self.out / "result.json").read_text())
        client.interactions.create.assert_called_once()
        client.files.delete._model_ledger_original.assert_not_called()

    def test_poll_failure_cancels_then_cleans(self):
        client = self.client(response("in_progress"), [TimeoutError()])
        client.interactions.cancel.return_value = {"id": "interaction-test", "status": "cancelled"}
        with self.assertRaises(TimeoutError):
            self.run_video(client)
        client.interactions.cancel.assert_called_once()
        client.interactions.delete.assert_called_once()
        client.files.delete._model_ledger_original.assert_called_once()
        result = json.loads((self.out / "result.json").read_text())
        self.assertEqual(result["usage"]["total_tokens"], 15)
        self.assertEqual(result["navigation_calls"], 1)
        self.assertEqual((self.out / "analysis.md").read_text(), "00:00 Red.")

    def test_unconfirmed_cancellation_retains_resources(self):
        client = self.client(response("in_progress"), [TimeoutError()])
        client.interactions.cancel.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.run_video(client)
        client.files.delete._model_ledger_original.assert_not_called()
        client.interactions.delete.assert_not_called()

    def test_incomplete_preserved_and_cleanup_errors_do_not_hide_answer(self):
        client = self.client(response("incomplete"))
        client.interactions.delete.side_effect = RuntimeError()
        result = self.run_video(client)
        self.assertEqual(result["status"], "incomplete")
        self.assertFalse(result["interaction_cleanup"]["api_accepted"])
        self.assertTrue(result["file_cleanup"]["api_accepted"])
        self.assertEqual((self.out / "analysis.md").read_text(), "00:00 Red.")

    def test_secret_and_signed_url_redaction(self):
        payload = agentic.safe_payload({"api_key": "never-show", "uri": "https://example.test/v.mp4?sig=secret&X-Amz-Credential=x",
                                       "message": "Bearer abcdefghijklmnopqrstuvwxyz"})
        self.assertNotIn("secret", json.dumps(payload))
        self.assertNotIn("never-show", json.dumps(payload))
        self.assertIn("REDACTED", payload["uri"])

    def test_youtube_uses_same_lifecycle_without_files_or_fake_hash(self):
        client = self.client(response("in_progress"), [response()])
        result = agentic.analyze_agentic_video(out=self.out, youtube_url="https://youtu.be/Uc-VmUuK-No",
            source_duration_seconds=7560, media_kind="general", poll_seconds=0, client_factory=lambda: client)
        request = dict(client.interactions.create.call_args.kwargs)
        request.pop("timeout")
        CreateModelInteraction.model_validate(request)
        self.assertEqual(request["input"][0]["uri"], "https://www.youtube.com/watch?v=Uc-VmUuK-No")
        self.assertNotIn("mime_type", request["input"][0])
        client.interactions.create.assert_called_once()
        client.files.upload.assert_not_called()
        client.files.delete.assert_not_called()
        client.interactions.delete.assert_called_once()
        self.assertEqual(result["settings"]["transport"], "youtube_url")
        self.assertFalse(result["file_cleanup"]["applicable"])
        self.assertIsNone(result["source"]["sha256"])
        self.assertIsNone(result["source"]["size_bytes"])
        self.assertIsNone(result["source"]["has_audio"])
        self.assertEqual(result["source"]["duration_source"], "caller_supplied_not_verified")
        saved = json.loads((self.out / "request.json").read_text())
        self.assertEqual(saved["input"][0]["uri"], request["input"][0]["uri"])
        self.assertEqual(json.loads((self.out / "interaction.json").read_text())["steps"], response()["steps"])

    def test_structured_response_and_exact_prompt_use_documented_sdk_fields(self):
        schema = {"type": "object", "properties": {"events": {"type": "array", "items": {"type": "string"}}}, "required": ["events"]}
        client = self.client()
        agentic.analyze_agentic_video(out=self.out, youtube_url="https://www.youtube.com/watch?v=Uc-VmUuK-No",
            source_duration_seconds=7560, media_kind="general", prompt_override="Return only supported events.",
            response_schema=schema, max_output_tokens=32768, client_factory=lambda: client)
        request = dict(client.interactions.create.call_args.kwargs)
        request.pop("timeout")
        CreateModelInteraction.model_validate(request)
        self.assertEqual(request["response_format"], {"type": "text", "mime_type": "application/json", "schema": schema})
        self.assertEqual(request["generation_config"]["max_output_tokens"], 32768)
        self.assertEqual((self.out / "prompt.txt").read_text(), "Return only supported events.")

    def test_youtube_rejects_offsets_playlists_credentials_and_other_hosts(self):
        bad = ["http://youtube.com/watch?v=Uc-VmUuK-No", "https://youtube.com.evil.test/watch?v=Uc-VmUuK-No",
               "https://user:pass@youtube.com/watch?v=Uc-VmUuK-No", "https://youtube.com:443/watch?v=Uc-VmUuK-No",
               "https://youtube.com/watch?v=Uc-VmUuK-No&t=60", "https://youtube.com/watch?v=Uc-VmUuK-No&list=playlist",
               "https://youtube.com/watch?v=Uc-VmUuK-No#t=60", "https://youtu.be/Uc-VmUuK-No?start=60",
               "https://youtu.be/Uc-VmUuK-No/extra", "https://youtube.com/watch?v=bad", "https://youtube.com/playlist?list=x",
               "https://youtube.com/watch?v=Uc-VmUuK-No&v=Uc-VmUuK-No"]
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                agentic.canonical_youtube_url(value)

    def test_source_and_override_validation_happens_before_client(self):
        factory = Mock()
        base = {"out": self.out, "media_kind": "general", "client_factory": factory}
        url = {"youtube_url": "https://youtu.be/Uc-VmUuK-No", "source_duration_seconds": 7560}
        invalid = [{}, {**url, "video": self.video}, {"video": self.video, "source_duration_seconds": 1},
                   {**url, "prompt_override": "x", "question": "y"}, {**url, "prompt_override": "x" * 20001},
                   {**url, "prompt_override": " "}, {**url, "response_schema": []},
                   {**url, "response_schema": {"bad": float("nan")}}]
        invalid.extend({**url, "source_duration_seconds": value} for value in [None, 0, -1, float("inf"), True])
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                agentic.analyze_agentic_video(**base, **kwargs)
        factory.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_youtube_unknown_create_retains_outcome_without_files_cleanup(self):
        client = self.client()
        client.interactions.create.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            agentic.analyze_agentic_video(out=self.out, youtube_url="https://youtu.be/Uc-VmUuK-No",
                source_duration_seconds=7560, media_kind="general", client_factory=lambda: client)
        result = json.loads((self.out / "result.json").read_text())
        self.assertTrue(result["create_outcome_unknown"])
        self.assertEqual(result["source"]["youtube_id"], "Uc-VmUuK-No")
        client.interactions.create.assert_called_once()
        client.files.upload.assert_not_called()
        client.files.delete.assert_not_called()
        client.interactions.delete.assert_not_called()

    def test_youtube_cli_arguments_and_mutual_exclusion(self):
        args = ["--youtube-url", "https://youtu.be/Uc-VmUuK-No", "--duration-seconds", "7560",
                "--out", str(self.out), "--media-kind", "general"]
        with patch.object(agentic, "analyze_agentic_video", return_value={"status": "completed"}) as run, patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(agentic.main(args), 0)
            self.assertEqual(run.call_args.kwargs["source_duration_seconds"], 7560)
            self.assertIsNone(run.call_args.kwargs["video"])
        with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
            agentic.main([*args, "--video", str(self.video)])


if __name__ == "__main__":
    unittest.main()
