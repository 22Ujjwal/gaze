"""Long-source bounds, case continuity and publication boundaries."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.documentary_analysis import export_reviewed_run, prompt_for, validate_analysis, validate_saved_analysis


def fixture():
    return {"summary": "Synthetic fixture, not a patient observation.",
            "recording_structure": "Two scripted segments.",
            "patient_threads": [{"id": "case-01", "label": "Simulation case",
                "continuity_basis": "The simulation title repeats.", "summary": "A training scene."}],
            "chapters": [{"id": "chapter-01", "start_seconds": 0, "end_seconds": 7566,
                "title": "Training recording", "summary": "Fixture only.", "thread_ids": ["case-01"]}],
            "events": [{"id": "event-01", "start_seconds": 7500, "end_seconds": 7566,
                "thread_id": "case-01", "category": "discussion", "evidence_type": "audible",
                "summary": "A simulated discussion.", "uncertainty": "No clinical reference."}],
            "unresolved_questions": [], "limitations": ["Synthetic fixture."]}


class DocumentaryTests(unittest.TestCase):
    def test_long_source_and_last_interval_preserved(self):
        value = validate_analysis(json.dumps(fixture()), 7566)
        self.assertEqual(value["events"][0]["end_seconds"], 7566)
        self.assertIn("0 through 7566 seconds", prompt_for(7566))
        self.assertIn("No inference of absent care", prompt_for(7566))

    def test_cross_case_links_invalid_order_and_timestamps_rejected(self):
        for field, value in [("thread_id", "unseen-case"), ("start_seconds", -1),
                             ("end_seconds", 7567), ("end_seconds", 7500),
                             ("start_seconds", True), ("end_seconds", float("inf"))]:
            data = fixture()
            data["events"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_analysis(json.dumps(data), 7566)
        for kind in ["patient_threads", "chapters", "events"]:
            data = fixture()
            data[kind].append(copy.deepcopy(data[kind][0]))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                validate_analysis(json.dumps(data), 7566)
        data = fixture()
        data["events"].append({**data["events"][0], "id": "event-02", "start_seconds": 10, "end_seconds": 20})
        with self.assertRaises(ValueError):
            validate_analysis(json.dumps(data), 7566)

    def test_unknown_case_is_not_forced_to_match_a_patient(self):
        data = fixture()
        data["events"][0]["thread_id"] = None
        data["chapters"][0]["thread_ids"] = []
        data["patient_threads"] = []
        self.assertIsNone(validate_analysis(json.dumps(data), 7566)["events"][0]["thread_id"])

    def test_provider_output_and_index_validation_have_separate_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "result.json").write_text('{"status":"completed"}')
            (root / "analysis.md").write_text('not JSON')
            with self.assertRaises(ValueError):
                validate_saved_analysis(root, 7566)
            self.assertEqual(json.loads((root / "validation.json").read_text())["status"], "failed")
            self.assertEqual(json.loads((root / "result.json").read_text())["status"], "completed")
            (root / "analysis.md").write_text(json.dumps(fixture()))
            validate_saved_analysis(root, 7566)
            self.assertEqual(json.loads((root / "validation.json").read_text())["status"], "passed")

    def test_export_omits_private_trace_identifiers_and_opaque_signatures(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = {"status": "completed", "settings": {"transport": "youtube_url"}, "source": {
                "youtube_id": "Uc-VmUuK-No", "duration_seconds": 7566},
                "model_requested": "gemini-4-argon", "model_returned": "gemini-4-argon",
                "navigation_calls": 1, "navigation_results": 1, "usage": {"total_tokens": 12},
                "started_at_utc": "2026-10-25T20:00:00Z", "interaction_id": "private-id",
                "interaction_cleanup": {"api_accepted": True}}
            (root / "result.json").write_text(json.dumps(result))
            (root / "documentary.json").write_text(json.dumps({"title": "Test recording",
                "prompt_sha256": "abc", "response_schema_sha256": "def"}))
            (root / "interaction.json").write_text(json.dumps({"id": "private-id",
                "steps": [{"type": "processing_call", "id": "private-step-id", "signature": "opaque-secret"}]}))
            (root / "analysis.md").write_text(json.dumps(fixture()))
            out = root / "public.json"
            document = export_reviewed_run(root, out)
            self.assertEqual(document["run"]["processing_steps"], [{"index": 0, "type": "processing_call"}])
            self.assertFalse(document["source"]["byte_hash_verified"])
            self.assertIsNone(document["run"]["cost_usd"])
            self.assertFalse(document["run"]["accuracy_measured"])
            for secret in ["private-id", "private-step-id", "opaque-secret"]:
                self.assertNotIn(secret, out.read_text())
            original = (root / "analysis.md").read_text()
            review = {"scope": "Text consistency only, not clinical review.",
                "findings": [{"event_ids": ["event-01"], "note": "An unresolved observation."}]}
            (root / "content-review.json").write_text(json.dumps(review))
            document = export_reviewed_run(root, out)
            self.assertEqual(document["content_review"], review)
            self.assertEqual((root / "analysis.md").read_text(), original)
            review["findings"][0]["event_ids"] = ["unknown-event"]
            (root / "content-review.json").write_text(json.dumps(review))
            with self.assertRaises(ValueError):
                export_reviewed_run(root, out)
            result["status"] = "incomplete"
            (root / "result.json").write_text(json.dumps(result))
            with self.assertRaises(ValueError):
                export_reviewed_run(root, out)


if __name__ == "__main__":
    unittest.main()
