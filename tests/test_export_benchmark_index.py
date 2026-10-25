import copy
import unittest

from scripts.export_benchmark_index import export_data
from scripts.export_tracer_demo import LABELS


class BenchmarkIndexTest(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "media_kind": "published", "clinical_data_supplied": False,
            "synthetic_anchor_utc": "2000-01-01T00:00:00Z",
            "source": {"sha256": "a"*64, "duration_seconds": 75, "url": "https://www.youtube.com/watch?v=Uc-VmUuK-No", "path": "/private/source.mp4"},
            "selection": {"start_seconds": 0, "end_seconds": 75},
            "clips": [{"video_id": "clip0", "source_start_seconds": 0, "source_end_seconds": 60, "duration_seconds": 60},
                      {"video_id": "clip1", "source_start_seconds": 60, "source_end_seconds": 75, "duration_seconds": 15}],
        }
        self.composition = {"source_url": self.manifest["source"]["url"], "source_sha256": "a"*64,
                            "segments": [{"start_seconds": 0, "end_seconds": 60, "source_start_seconds": 288, "source_end_seconds": 348},
                                         {"start_seconds": 60, "end_seconds": 75, "source_start_seconds": 2398, "source_end_seconds": 2413}]}
        self.build = {"status": "completed", "model_requested": "gemini-4-argon", "upstream_commit": "test", "ledger_recording_errors": 0}
        self.matrix = [[0]*len(LABELS), [1]*len(LABELS)]
        self.captions = {"clip0": "Staff stand by a trolley.", "clip1": "The scene changes."}

    def run_export(self, **kwargs):
        return export_data(self.manifest, self.composition, self.build, self.matrix, self.captions, "Exact saved report.\n", **kwargs)

    def test_exact_saved_data_partial_bin_and_no_private_fields(self):
        result = self.run_export(reviewed=True)
        self.assertEqual(result["bins"][-1]["end_seconds"], 75)
        self.assertEqual(result["bins"][-1]["caption"], "The scene changes.")
        self.assertEqual(result["report"]["markdown"], "Exact saved report.\n")
        self.assertNotIn("path", result["source"])
        self.assertEqual(result["composition"]["segments"][1]["source_start_seconds"], 2398)
        self.assertEqual(result["bins"][0]["id"], "bin-000")

    def test_requires_review(self):
        with self.assertRaisesRegex(ValueError, "review"):
            self.run_export()

    def test_rejects_hash_mismatch(self):
        self.composition["source_sha256"] = "b"*64
        with self.assertRaisesRegex(ValueError, "hash"):
            self.run_export(reviewed=True)

    def test_rejects_gaps_and_time_stretch(self):
        original = copy.deepcopy(self.composition)
        for key, value in [("start_seconds", 61), ("source_end_seconds", 2414)]:
            with self.subTest(key=key):
                self.composition = copy.deepcopy(original)
                self.composition["segments"][1][key] = value
                with self.assertRaises(ValueError):
                    self.run_export(reviewed=True)

    def test_no_incomplete_or_clinical_build(self):
        self.build["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "complete"):
            self.run_export(reviewed=True)
        self.build["status"] = "completed"
        self.manifest["clinical_data_supplied"] = True
        with self.assertRaisesRegex(ValueError, "clinical"):
            self.run_export(reviewed=True)

    def test_no_incomplete_trace(self):
        self.build["ledger_recording_errors"] = 1
        with self.assertRaisesRegex(ValueError, "trace"):
            self.run_export(reviewed=True)

    def test_rejects_bad_bits_missing_caption_and_secret_shaped_text(self):
        self.matrix[0][0] = 2
        with self.assertRaisesRegex(ValueError, "matrix"):
            self.run_export(reviewed=True)
        self.matrix[0][0] = 0
        self.captions["clip0"] = "/Users/person/private.json"
        with self.assertRaisesRegex(ValueError, "local path"):
            self.run_export(reviewed=True)


if __name__ == "__main__":
    unittest.main()
