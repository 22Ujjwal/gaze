"""Exercise upstream pipeline and viewer with fake Gemini responses, offline."""
from __future__ import annotations

import json
import datetime as dt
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

    def test_published_pipeline_keeps_perception_prompt_and_unknown_ehr(self):
        store = self.root / "published"
        prepare_video.prepare_video(self.source, store, height=90, media_kind="published",
                                    source_url="https://example.org/published-fixture")
        client = SimpleNamespace(models=FakeModels())
        with patch.dict(os.environ, {}), patch("tracer.backends.gemini.get_gemini_client", return_value=client):
            result = run_video.build_video(store)
            from tracer.perception.prompts import load_prompt
            self.assertEqual(client.models.inputs[0].parts[0].text, load_prompt("perception_prompt").prompt)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["calls_by_role"], {"perception": 1, "report": 1})
        report = client.models.inputs[-1]
        self.assertIn("published footage", report)
        self.assertNotIn("fictional", report)
        self.assertNotIn("different characters", report)
        self.assertIn("no separate second camera", report)
        self.assertIn("90 pixels high", report)
        self.assertIn(run_video.UNKNOWN_MEDS, report)
        self.assertNotIn(run_video.EMPTY_MEDS_ASSERTION, report)
        self.assertIn("Retain the upstream six-section report format", report)

    def test_published_manifest_missing_source_is_rejected_before_model(self):
        store = self.root / "published-without-source"
        manifest = prepare_video.prepare_video(self.source, store, height=90, media_kind="published",
                                               source_url="https://example.org/published-fixture")
        manifest["source"]["url"] = None
        (store / "manifest.json").write_text(json.dumps(manifest))
        with patch("tracer.backends.gemini.get_gemini_client") as factory:
            with self.assertRaisesRegex(ValueError, "source_url"):
                run_video.build_video(store)
            factory.assert_not_called()

    def test_report_context_is_limited_to_its_hour_and_handles_partial_final_hour(self):
        # Synthetic metadata for 2h 6m 5.761s: no long media encoding or model calls.
        clips = []
        for index in range(127):
            offset = index * 60
            length = 60 if index < 126 else 5.761
            clips.append({
                "synthetic_minute_utc": (prepare_video.ANCHOR + dt.timedelta(seconds=offset)).isoformat(),
                "source_start_seconds": 120 + offset,
                "source_end_seconds": 120 + offset + length,
                "duration_seconds": length,
            })
        manifest = {"media_kind": "published", "clips": clips, "encoding": {"height": 540}}
        original = "Original upstream report prompt.\n" + run_video.EMPTY_MEDS_ASSERTION
        for hour, count, seconds, first_offset, last_offset in (
                (0, 60, 3600, 120, 3720), (1, 60, 3600, 3720, 7320),
                (2, 7, 365.761, 7320, 7685.761)):
            with self.subTest(hour=hour):
                prompt = run_video.report_context(original, manifest,
                    hour_start=prepare_video.ANCHOR + dt.timedelta(hours=hour))
                self.assertEqual(prompt.count(": source seconds "), count)
                self.assertIn(f"Only {seconds:g} seconds", prompt)
                self.assertIn(f"original offsets {first_offset:g}–{last_offset:g} seconds", prompt)
                self.assertEqual("partial-hour source coverage" in prompt, hour == 2)
                self.assertEqual("one full source hour" in prompt, hour != 2)
                self.assertNotIn(run_video.EMPTY_MEDS_ASSERTION, prompt)
                for other in set(range(3)) - {hour}:
                    self.assertNotIn(f"2000-01-01T{other:02d}:", prompt)
        with self.assertRaisesRegex(ValueError, "No source clips"):
            run_video.report_context(original, manifest,
                                     hour_start=prepare_video.ANCHOR + dt.timedelta(hours=3))

        # Existing direct callers can still pass two arguments.
        prompt = run_video.report_context(original, manifest)
        self.assertEqual(prompt.count(": source seconds "), 127)
        self.assertIn("spans more than one indexing hour", prompt)
        self.assertNotIn("partial-hour source coverage", prompt)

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
