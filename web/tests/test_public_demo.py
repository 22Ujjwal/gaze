"""Check the publishable artifact, without network calls or private run access."""
import json
import re
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]


class PublicDemoTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((WEB / "demo.json").read_text())
        self.whole_video = json.loads((WEB / "tracer" / "whole-video.json").read_text())

    def test_whole_video_fixture_is_bounded_and_never_publishes_media(self):
        data = self.whole_video
        self.assertEqual(data["kind"], "saved_whole_video_analysis")
        self.assertFalse(data["source"]["published"])
        self.assertEqual(data["run"]["status"], "completed")
        self.assertEqual(data["run"]["prompt_tokens"] + data["run"]["output_tokens"],
                         data["run"]["total_tokens"])
        self.assertEqual(data["run"]["remote_cleanup"], "deletion_accepted")
        self.assertTrue(data["events"])
        for event in data["events"]:
            self.assertGreaterEqual(event["start_seconds"], 0)
            self.assertGreater(event["end_seconds"], event["start_seconds"])
            self.assertLessEqual(event["end_seconds"], data["source"]["duration_seconds"])
        page = (WEB / "tracer" / "index.html").read_text()
        self.assertIn("Local video not published", page)
        self.assertIn("<video", page)
        app = (WEB / "tracer" / "app.js").read_text()
        self.assertIn("['127.0.0.1', 'localhost']", app)
        self.assertIn("./source.mp4", app)

    def test_usage_reconciles_and_missing_cost_stays_unknown(self):
        run = self.data["tracer_run"]
        self.assertEqual(sum(role["calls"] for role in run["roles"]), run["model_calls"])
        self.assertEqual(sum(role["total_tokens"] for role in run["roles"]), run["total_tokens"])
        self.assertEqual(sum(item["total_tokens"] for item in self.data["segments"]), run["roles"][0]["total_tokens"])
        self.assertIsNone(run["dollar_cost"])
        self.assertFalse(run["accuracy_measured"])

    def test_source_coverage_has_no_gaps_or_fabricated_final_minute(self):
        end = 0
        for segment in self.data["segments"]:
            self.assertEqual(segment["start_seconds"], end)
            self.assertAlmostEqual(segment["end_seconds"] - segment["start_seconds"], segment["duration_seconds"])
            end = segment["end_seconds"]
        self.assertEqual(end, self.data["source"]["duration_seconds"])
        self.assertEqual(self.data["segments"][-1]["duration_seconds"], 38.87)
        self.assertTrue(self.data["source"]["fictional"])
        self.assertFalse(self.data["source"]["patient_records_supplied"])

    def test_published_files_have_no_local_paths_keys_or_media(self):
        forbidden = re.compile(r"/Users/|/home/|AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN .*PRIVATE KEY-----")
        for name in ("index.html", "study.css", "styles.css", "demo.json"):
            self.assertIsNone(forbidden.search((WEB / name).read_text()), name)
        self.assertFalse(list(WEB.rglob("*.mp4")))
        self.assertFalse(list(WEB.rglob("*.env")))
        words = " ".join(item["summary"] for item in self.data["segments"]).split()
        self.assertLess(len(words), 200)

    def test_local_assets_exist_and_whole_video_is_not_implied(self):
        html = (WEB / "index.html").read_text()
        for match in re.findall(r'(?:src|href)="([^"#][^"]*)"', html):
            if not match.startswith(("https:", "http:")):
                target = WEB / match.lstrip('/')
                if match.endswith('/'):
                    target /= 'index.html'
                self.assertTrue(target.is_file(), match)
        whole = self.data["whole_video_run"]
        self.assertIn(whole["status"], ("pending", "complete"))
        if whole["status"] == "complete":
            self.assertTrue(whole["description"])
            self.assertTrue(whole["details"])
            self.assertTrue(whole["note"])
            self.assertEqual(whole["source_duration_seconds"], self.data["source"]["duration_seconds"])
            self.assertEqual(whole["source_sha256"], self.data["source"]["sha256"])
            self.assertEqual(whole["prompt_tokens"] + whole["output_tokens"], whole["total_tokens"])
            self.assertFalse(whole["matched_comparison"])
            self.assertFalse(whole["accuracy_measured"])
            self.assertIsNone(whole["dollar_cost"])
        self.assertIn("No scored surgical comparison yet", html)
        self.assertIn("Not analyzed here", html)
        self.assertIn('href="/analyze/"', html)

    def test_build_publishes_only_reviewed_assets(self):
        # A stale output must not survive a new deployment.
        output = WEB / "dist"
        output.mkdir(exist_ok=True)
        (output / "stale-private-trace.json").write_text("test sentinel")
        subprocess.run(["node", str(WEB / "build.mjs")], check=True, capture_output=True)
        expected = {"index.html", "styles.css", "study.css", "demo.json", "assets/mark.svg",
                    "analyze/index.html", "analyze/styles.css", "analyze/app.js",
                    "features/index.html", "features/app.js", "features/features.json", "sources/index.html",
                    "tracer/index.html", "tracer/styles.css", "tracer/app.js", "tracer/source-time.mjs",
                    "tracer/timeline.mjs", "tracer/demo.json", "tracer/whole-video.json", "tracer/provenance.json", "tracer/LICENSE.txt",
                    "documentary/index.html", "documentary/styles.css", "documentary/app.js",
                    "documentary/model.mjs", "documentary/events.mjs", "documentary/provenance.json", "documentary/analysis.json",
                    "assets/state.mjs", "assets/marked.esm.js", "assets/purify.es.mjs",
                    "assets/vendor/marked-LICENSE", "assets/vendor/DOMPurify-LICENSE",
                    "assets/vendor/DOMPurify-LICENSE-MPL", "assets/vendor/README.md"}
        actual = {str(path.relative_to(output)) for path in output.rglob("*") if path.is_file()}
        self.assertEqual(actual, expected)
        for name in expected:
            if (WEB / name).is_file() and name != 'analyze/app.js':
                self.assertEqual((output / name).read_bytes(), (WEB / name).read_bytes())
            if name.endswith(('.json', '.html', '.js', '.mjs')):
                forbidden = re.search(r'/Users/|AIza[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{32,}', (output / name).read_text())
                self.assertIsNone(forbidden, f'Private data found in {name}')


if __name__ == "__main__":
    unittest.main()
