"""Freeze the surgical source/request before one call; retain failures honestly."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import surgery_analysis as surgery
from tests.test_documentary_analysis import fixture


class SurgeryAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video = self.root / "surgery.mp4"
        self.video.write_bytes(b"test media bytes")
        self.out = self.root / "attempt"
        self.args = {"source_url": "https://jomi.com/article/336/procedure", "title": "Surgical fixture"}
        self.media = patch.object(surgery, "inspect_media", return_value={"duration_seconds": 7566, "has_audio": True})
        self.media.start()
        self.addCleanup(self.media.stop)
        self.addCleanup(self.temp.cleanup)

    def run_fake(self, *, status="completed", text=None, fail=False, recording_errors=None, interaction_recording_errors=None):
        def fake(video, run, **kwargs):
            self.assertTrue((self.out / "plan.json").is_file())
            self.assertTrue((self.out / "response-schema.json").is_file())
            self.assertEqual((self.out / "prompt.txt").read_text(), kwargs["prompt_override"])
            self.assertEqual(kwargs["max_output_tokens"], 16384)
            self.assertEqual(kwargs["thinking"], "medium")
            self.assertNotIn("response_schema", kwargs)
            self.assertNotIn("question", kwargs)
            run.mkdir()
            plan = json.loads((self.out / "plan.json").read_text())
            result = {"status": status, "source": plan["source"], "model_requested": "gemini-4-argon",
                      "model_returned": "gemini-4-argon", "started_at_utc": "2026-10-25T00:00:00Z",
                      "settings": {"transport": "files_api", "processing": "agentic"},
                      "usage": {"total_tokens": 12}, "file_cleanup": {"api_accepted": True},
                      "interaction_cleanup": {"api_accepted": True},
                      "recording_errors": recording_errors if recording_errors is not None else 0,
                      "interaction_recording_errors": interaction_recording_errors or []}
            (run / "result.json").write_text(json.dumps(result))
            (run / "analysis.md").write_text(text if text is not None else json.dumps(fixture()))
            (run / "interaction.json").write_text(json.dumps({"id": "private-id", "steps": [
                {"type": "processing_call", "signature": "private-signature"}]}))
            if fail:
                raise TimeoutError("Provider uncertainty")
            return result
        return patch.object(surgery.agentic_video, "analyze_agentic_video", side_effect=fake)

    def test_one_call_frozen_request_and_private_allowlisted_envelope(self):
        with self.run_fake() as runner:
            document = surgery.analyze_surgery(self.video, self.out, **self.args)
        runner.assert_called_once()
        self.assertEqual(document["source"]["sha256"], surgery.sha256_file(self.video))
        self.assertEqual(document["run"]["usage"], {"total_tokens": 12})
        self.assertFalse(document["run"]["accuracy_measured"])
        self.assertIsNone(document["run"]["cost_usd"])
        self.assertNotIn("private-signature", (self.out / "analysis.json").read_text())
        self.assertNotIn("private-id", (self.out / "analysis.json").read_text())

    def test_incomplete_provider_output_is_not_published_or_retried(self):
        with self.run_fake(status="incomplete") as runner, self.assertRaises(RuntimeError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        runner.assert_called_once()
        self.assertFalse((self.out / "analysis.json").exists())
        self.assertEqual(json.loads((self.out / "run/result.json").read_text())["status"], "incomplete")

    def test_invalid_json_preserves_completed_provider_result(self):
        with self.run_fake(text="unparseable output") as runner, self.assertRaises(ValueError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        runner.assert_called_once()
        self.assertEqual(json.loads((self.out / "run/result.json").read_text())["status"], "completed")
        self.assertEqual(json.loads((self.out / "run/validation.json").read_text())["status"], "failed")
        self.assertFalse((self.out / "analysis.json").exists())

    def test_recording_failures_preserve_provider_result_but_block_envelope(self):
        for field in ("recording_errors", "interaction_recording_errors"):
            with self.subTest(field=field):
                self.out = self.root / field
                error = 1 if field == "recording_errors" else [{"class": "OSError"}]
                with self.run_fake(**{field: error}) as runner, self.assertRaisesRegex(RuntimeError, "Trace recording"):
                    surgery.analyze_surgery(self.video, self.out, **self.args)
                runner.assert_called_once()
                self.assertFalse((self.out / "analysis.json").exists())
                self.assertEqual(json.loads((self.out / "run/result.json").read_text())["status"], "completed")

    def test_missing_trace_audit_fields_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError, "Trace recording"):
            surgery.require_complete_trace({"status": "completed"})

    def test_real_integer_counter_and_legacy_empty_list_are_valid(self):
        for zero in (0, []):
            surgery.require_complete_trace({"status": "completed", "recording_errors": zero, "interaction_recording_errors": []})
        for invalid in (False, None, "0", 1):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                surgery.require_complete_trace({"status": "completed", "recording_errors": invalid, "interaction_recording_errors": []})

    def test_presentation_adaptation_preserves_narrative_and_timestamps(self):
        payload = fixture()
        payload["chapters"][0].pop("title")
        payload["chapters"][0]["id"] = "chap-01-animated-overview"
        old = "event-" + "a"*40
        payload["events"][0]["id"] = old
        adapted, changes = surgery.adapt_presentation(payload)
        self.assertEqual(len(changes), 2)
        self.assertNotIn("title", payload["chapters"][0])
        self.assertEqual(adapted["chapters"][0]["title"], "Animated overview")
        self.assertEqual(adapted["events"][0]["id"], "event-001")
        for key in ("summary", "start_seconds", "end_seconds", "uncertainty"):
            self.assertEqual(adapted["events"][0][key], payload["events"][0][key])
        surgery.validate_analysis(json.dumps(adapted), 7566)

    def test_recovery_retains_original_bytes_and_makes_no_model_call(self):
        payload = fixture()
        payload["chapters"][0].pop("title")
        text = json.dumps(payload)
        with self.run_fake(text=text), self.assertRaises(ValueError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        original = (self.out / "run/analysis.md").read_bytes()
        failed = (self.out / "run/validation.json").read_bytes()
        destination = self.root / "presentation"
        with patch.object(surgery.agentic_video, "analyze_agentic_video") as model:
            document = surgery.adapt_saved_surgery_presentation(self.out, destination)
        model.assert_not_called()
        self.assertEqual((self.out / "run/analysis.md").read_bytes(), original)
        self.assertEqual((destination / "original-validation.json").read_bytes(), failed)
        self.assertEqual(document["run"]["presentation_adaptation"]["additional_model_calls"], 0)
        event_id = document["analysis"]["events"][0]["id"]
        review = {"scope": "AI source review, not clinical verification.",
                  "findings": [{"event_ids": [event_id], "note": "Narrated claims remain unverified."}]}
        public = self.root / "public/analysis.json"
        exported = surgery.export_reviewed_presentation(destination, public, review)
        self.assertEqual(exported["content_review"], review)
        self.assertNotIn("private-signature", public.read_text())
        with self.assertRaisesRegex(ValueError, "already exists"):
            surgery.export_reviewed_presentation(destination, public, review)
        review["findings"][0]["event_ids"] = ["unknown-event"]
        with self.assertRaisesRegex(ValueError, "unknown event"):
            surgery.export_reviewed_presentation(destination, self.root / "bad-public.json", review)

    def presentation_fixture(self):
        payload = fixture()
        payload["chapters"][0].pop("title")
        with self.run_fake(text=json.dumps(payload)), self.assertRaises(ValueError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        presentation = self.root / "presentation"
        document = surgery.adapt_saved_surgery_presentation(self.out, presentation)
        review = {"scope": "AI publication review only.", "findings": []}
        return presentation, document, review

    def test_export_drops_extra_provider_fields_at_every_metadata_level(self):
        presentation, document, review = self.presentation_fixture()
        private = {"file_uri": "https://generativelanguage.googleapis.com/v1beta/files/FAKE-TEST-RESOURCE",
                   "signature": "FAKE-TEST-SIGNATURE"}
        document["debug_provider_payload"] = private
        for target in (document["source"], document["run"], document["run"]["settings"],
                       document["run"]["cleanup"], document["run"]["presentation_adaptation"],
                       document["run"]["presentation_adaptation"]["changes"][0],
                       document["run"]["processing_steps"][0]):
            target["debug_provider_payload"] = private
        document["run"]["usage"] = {"total_tokens": 235872, "total_input_tokens": 1804,
            "total_output_tokens": 10944, "total_thought_tokens": 24845, "total_tool_use_tokens": 198279,
            "input_tokens_by_modality": [{"modality": "text", "tokens": 1804, "signature": "FAKE-TEST-SIGNATURE"}],
            "debug_provider_payload": private}
        (presentation / "analysis.json").write_text(json.dumps(document))
        exported = surgery.export_reviewed_presentation(presentation, self.root / "public.json", review)
        text = json.dumps(exported)
        self.assertNotIn("FAKE-TEST", text)
        self.assertNotIn("debug_provider_payload", text)
        self.assertEqual(exported["run"]["usage"], {"total_tokens": 235872, "total_input_tokens": 1804,
            "total_output_tokens": 10944, "total_thought_tokens": 24845, "total_tool_use_tokens": 198279,
            "input_tokens_by_modality": [{"modality": "text", "tokens": 1804}]})
        self.assertEqual(exported["analysis"], document["analysis"])
        self.assertEqual(exported["run"]["presentation_adaptation"]["original_output_sha256"],
                         document["run"]["presentation_adaptation"]["original_output_sha256"])

    def test_export_rejects_nested_scalar_or_private_text_before_writing(self):
        presentation, document, review = self.presentation_fixture()
        for value in ({"signature": "FAKE-TEST-SIGNATURE"},
                      "https://generativelanguage.googleapis.com/v1beta/files/FAKE-TEST-RESOURCE",
                      "https://example.org/video?X-Goog-Signature=FAKE-TEST-SIGNATURE"):
            with self.subTest(value=value):
                document["source"]["source_note"] = value
                (presentation / "analysis.json").write_text(json.dumps(document))
                target = self.root / "rejected.json"
                with self.assertRaises(ValueError):
                    surgery.export_reviewed_presentation(presentation, target, review)
                self.assertFalse(target.exists())

    def test_uncertain_failure_keeps_frozen_plan_and_does_not_retry(self):
        with self.run_fake(fail=True) as runner, self.assertRaises(TimeoutError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        runner.assert_called_once()
        self.assertTrue((self.out / "plan.json").exists())
        self.assertFalse(json.loads((self.out / "status.json").read_text())["automatic_retry"])

    def test_existing_attempt_and_credential_bearing_urls_rejected_before_call(self):
        for url in ["https://secret@jomi.com/article/336", "https://jomi.com/article/336?token=secret"]:
            with self.subTest(url=url), self.run_fake() as runner, self.assertRaises(ValueError):
                surgery.analyze_surgery(self.video, self.out, **{**self.args, "source_url": url})
            runner.assert_not_called()
        self.out.mkdir()
        with self.run_fake() as runner, self.assertRaises(ValueError):
            surgery.analyze_surgery(self.video, self.out, **self.args)
        runner.assert_not_called()

    def test_prompt_separates_observation_narration_and_animation(self):
        prompt = surgery.prompt_for(6484.92)
        for phrase in ["actual operative footage from animation", "not a generic surgical textbook sequence",
                       "No clinical record, benchmark questions or answer key", "absent footage is not absent",
                       "local playback time 0 through 6484.92"]:
            self.assertIn(phrase, prompt)


if __name__ == "__main__":
    unittest.main()
