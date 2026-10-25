"""Offline checks against encoded media, not mocked ffmpeg calls."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts/prepare_video.py"
SPEC = importlib.util.spec_from_file_location("prepare_video", MODULE_PATH)
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)


class PrepareVideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory()
        cls.root = Path(cls.workspace.name)
        cls.ffmpeg = get_ffmpeg_exe()
        cls.source = cls.root / "scene.mp4"
        subprocess.run([
            cls.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=5:d=65",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=65",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(cls.source),
        ], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.workspace.cleanup()

    def test_partial_minute_audio_empty_ehr_and_source_offsets(self):
        out = self.root / "with-audio"
        manifest = prepare.prepare_video(
            self.source, out, source_url="https://example.org/fictional-scene",
            start_seconds=2, height=90,
        )
        self.assertEqual(len(manifest["clips"]), 2)
        self.assertEqual(manifest["clips"][0]["source_start_seconds"], 2)
        self.assertEqual(manifest["clips"][1]["source_start_seconds"], 62)
        self.assertAlmostEqual(manifest["clips"][1]["duration_seconds"], 3, delta=0.1)
        self.assertAlmostEqual(manifest["clips"][1]["encoded_duration_seconds"], 3, delta=0.3)
        self.assertTrue(all(clip["has_audio"] for clip in manifest["clips"]))
        self.assertEqual(manifest["source"]["sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(manifest["source"]["url"], "https://example.org/fictional-scene")
        self.assertEqual(manifest["media_kind"], "fictional")
        self.assertFalse(manifest["clinical_data_supplied"])
        self.assertEqual(manifest["synthetic_anchor_utc"], "2000-01-01T00:00:00Z")
        self.assertEqual(json.loads((out / "manifest.json").read_text()), manifest)
        for table, columns in (("medications", prepare.MEDICATION_COLUMNS), ("flowsheet", prepare.FLOWSHEET_COLUMNS)):
            with (out / "ehr" / f"{table}.csv").open() as source:
                reader = csv.DictReader(source)
                self.assertEqual(reader.fieldnames, columns)
                self.assertEqual(list(reader), [])
        for name, empty in (("events", []), ("encounters", []), ("demographics", {})):
            self.assertEqual(json.loads((out / f"{name}.json").read_text()), empty)
        with (out / "stays.csv").open() as source:
            stay = next(csv.DictReader(source))
        self.assertEqual(stay["end_time_utc"], "2000-01-01T00:01:00Z")
        self.assertEqual((out / "clips.txt").read_text().splitlines(), [c["video_id"] for c in manifest["clips"]])

    def test_silent_subminute_and_requested_limit(self):
        silent = self.root / "silent.mp4"
        subprocess.run([
            self.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "lavfi", "-i", "color=c=red:s=160x90:r=5:d=8",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(silent),
        ], check=True)
        manifest = prepare.prepare_video(silent, self.root / "silent-store", max_minutes=0.1, height=90, media_kind="synthetic")
        self.assertEqual(len(manifest["clips"]), 1)
        self.assertEqual(manifest["selection"]["duration_seconds"], 6)
        self.assertFalse(manifest["source"]["has_audio"])
        self.assertFalse(manifest["clips"][0]["has_audio"])
        self.assertAlmostEqual(manifest["clips"][0]["encoded_duration_seconds"], 6, delta=0.3)

    def test_published_source_preserves_provenance_without_claiming_permission(self):
        # The bytes remain synthetic; only the declared source category is under test.
        manifest = prepare.prepare_video(
            self.source, self.root / "published", max_minutes=0.05, height=90,
            media_kind="published", source_url=" https://example.org/published-video ",
        )
        self.assertEqual(manifest["media_kind"], "published")
        self.assertEqual(manifest["source"]["url"], "https://example.org/published-video")
        self.assertIn("does not verify", manifest["source"]["permission_note"])
        self.assertEqual(manifest["encoding"]["camera_views"], ["lt"])
        self.assertEqual(manifest["encoding"]["height"], 90)
        self.assertFalse(manifest["clinical_data_supplied"])
        self.assertTrue(manifest["clips"][0]["has_audio"])
        self.assertEqual(json.loads((self.root / "published/manifest.json").read_text()), manifest)

    def test_published_requires_viewing_url_before_creating_store(self):
        out = self.root / "invalid-published"
        for url in (None, "", " ", "local.mp4", "file:///tmp/video.mp4",
                    "https://user:password@example.org/video"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "source_url"):
                prepare.prepare_video(self.source, out, media_kind="published", source_url=url)
            self.assertFalse(out.exists())

    def test_refuses_existing_content_without_modifying_it(self):
        out = self.root / "existing"
        out.mkdir()
        sentinel = out / "manifest.json"
        sentinel.write_text('{"old_source": true}')
        with self.assertRaisesRegex(ValueError, "new or empty directory"):
            prepare.prepare_video(self.source, out)
        self.assertEqual(sentinel.read_text(), '{"old_source": true}')
        self.assertEqual(list(out.iterdir()), [sentinel])

    def test_rejects_invalid_selection_before_creating_store(self):
        out = self.root / "invalid"
        for kwargs in ({"max_minutes": 0}, {"start_seconds": -1}, {"start_seconds": 1000}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                prepare.prepare_video(self.source, out, **kwargs)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
