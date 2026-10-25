"""Exercise upstream pipeline and viewer with fake Gemini responses, offline."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from imageio_ffmpeg import get_ffmpeg_exe
from google.genai import types

from scripts import prepare_video, run_video

sys.path.insert(0, str(prepare_video.DEFAULT_TRACER_REPO))


class FakeModels:
    def __init__(self, *, invalid=False):
        self.invalid = invalid
        self.inputs = []

    def generate_content(self, *, model, contents, **kwargs):
        self.inputs.append(contents)
        if isinstance(contents, str):
            text = "Observation window: fictional excerpt.\nMedication records were not supplied."
        else:
            from tracer.tools.labels import ACTIVITY_LABELS
            labels = {label: "NO" for label in ACTIVITY_LABELS}
            if self.invalid:
                labels.pop(ACTIVITY_LABELS[0])
            text = json.dumps({"labels": labels, "summary": "Offline fixture: a plain blue frame."})
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=[types.Part(text=text)]))],
            model_version="fake-pinned-model", usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10, candidates_token_count=5, total_token_count=15,
            ),
        )


class RunVideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory()
        cls.root = Path(cls.workspace.name)
        cls.source = cls.root / "source.mp4"
        subprocess.run([
            get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=5:d=3",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(cls.source),
        ], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def test_pipeline_ledger_and_upstream_viewer_compatibility(self):
        store = self.root / "complete"
        prepare_video.prepare_video(self.source, store, height=90)
        client = SimpleNamespace(models=FakeModels())
        with patch.dict(os.environ, {}), patch("tracer.backends.gemini.get_gemini_client", return_value=client):
            result = run_video.build_video(store)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["calls_by_role"], {"perception": 1, "report": 1})
            self.assertEqual(result["model_versions_served"], ["fake-pinned-model"])
            self.assertEqual(result["usage"]["total_token_count"], 30)
            self.assertEqual(result["stage_counts"], {"perception_expected": 1, "perception_completed": 1,
                                                     "timeline_minutes": 1, "reports_completed": 1})
            self.assertNotIn(run_video.EMPTY_MEDS_ASSERTION, client.models.inputs[-1])
            self.assertIn("Only 3 seconds", client.models.inputs[-1])
            self.assertIn(run_video.UNKNOWN_MEDS, client.models.inputs[-1])
            from tracer.viewer.app import create_app
            viewer = create_app(pat_id="scene_001", chat_model="mock:agent").test_client()
            response = viewer.get("/api/patient/bundle")
            self.assertEqual(response.status_code, 200)
            bundle = response.json
            self.assertEqual(len(bundle["videos"]), 1)
            self.assertEqual(len(bundle["reports"]), 1)
            self.assertEqual(bundle["medication_data"], [])
            self.assertEqual(bundle["encounter_info"]["patient_age"], None)
            from tracer.tools.ehr_med import query_medications
            from tracer.tools.ehr_flowsheet import query_flowsheet
            self.assertEqual(query_flowsheet({}, "scene_001", "unused")["n_rows"], 0)
            self.assertEqual(query_medications({"start_pt": "2000-01-01 00:00", "end_pt": "2000-01-01 00:01"},
                                              "scene_001", "unused")["n_events_returned"], 0)
        records = [json.loads(line) for line in (store / "model-calls.jsonl").read_text().splitlines()]
        self.assertEqual(records[0]["transport"], ["inline"])
        self.assertEqual(records[0]["source"]["duration_seconds"], 3)
        self.assertEqual(records[1]["transport"], ["text"])
        with self.assertRaisesRegex(ValueError, "Build artifacts already exist"):
            run_video.build_video(store)

    def test_invalid_perception_fails_before_report_or_timeline(self):
        store = self.root / "invalid-perception"
        prepare_video.prepare_video(self.source, store, height=90)
        client = SimpleNamespace(models=FakeModels(invalid=True))
        with patch.dict(os.environ, {}), patch("tracer.backends.gemini.get_gemini_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "every taxonomy label"):
                run_video.build_video(store)
        result = json.loads((store / "build-result.json").read_text())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["model_call_count"], 1)
        self.assertEqual(result["stage_counts"]["perception_completed"], 0)
        self.assertFalse((store / "reports").exists())
        self.assertFalse((store / "timelines/scene_001.npz").exists())

    def test_changed_clip_is_rejected_before_model_initialization(self):
        store = self.root / "changed"
        manifest = prepare_video.prepare_video(self.source, store, height=90)
        (store / "video" / manifest["clips"][0]["video_id"]).write_bytes(b"changed")
        with patch("tracer.backends.gemini.get_gemini_client") as factory:
            with self.assertRaisesRegex(ValueError, "hash changed"):
                run_video.build_video(store)
            factory.assert_not_called()
        self.assertFalse((store / "model-calls.jsonl").exists())

    def test_missing_usage_is_unknown_instead_of_zero(self):
        ledger = self.root / "missing-usage.jsonl"
        ledger.write_text(json.dumps({"role": "report", "status": "success", "usage_metadata": None}) + "\n")
        summary = run_video.ledger_summary(ledger)
        self.assertEqual(summary["model_call_count"], 1)
        self.assertEqual(summary["calls_with_usage"], 0)
        self.assertIsNone(summary["usage"]["total_token_count"])


if __name__ == "__main__":
    unittest.main()
