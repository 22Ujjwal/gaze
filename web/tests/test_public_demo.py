"""Check the publishable artifact, without network calls or private run access."""
import json
from html.parser import HTMLParser
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import urlsplit

WEB = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "library/index.html", "benchmark/index.html", "analyze/index.html", "documentary/index.html", "tracer/index.html",
         "features/index.html", "sources/index.html", "cases/index.html")


class Navigation(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.inside = False
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav" and attrs.get("aria-label") == "Main navigation":
            self.inside = True
        elif self.inside and tag == "a":
            self.links.append({**attrs, "text": ""})

    def handle_data(self, data):
        if self.inside and self.links:
            self.links[-1]["text"] += data

    def handle_endtag(self, tag):
        if tag == "nav":
            self.inside = False


class PublicDemoTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((WEB / "demo.json").read_text())
        self.whole_video = json.loads((WEB / "tracer" / "whole-video.json").read_text())
        self.season = json.loads((WEB / "tracer" / "season.json").read_text())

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
        self.assertIn("Original video not published", page)
        self.assertIn("<video", page)
        app = (WEB / "tracer" / "app.js").read_text()
        self.assertIn("['127.0.0.1', 'localhost']", app)
        self.assertIn('id="sourceAvailabilityTitle"', page)
        self.assertIn('id="sourceAvailabilityDetail"', page)

    def test_season_fixture_has_six_complete_local_only_episodes(self):
        season = self.season
        self.assertEqual(season["kind"], "saved_whole_video_season")
        self.assertEqual(season["default_episode"], "s01e04")
        self.assertEqual([episode["id"] for episode in season["episodes"]],
                         [f"s01e{number:02d}" for number in range(1, 7)])
        for episode in season["episodes"]:
            source = episode["source"]
            self.assertFalse(source["published"])
            self.assertRegex(source["local_video"], r"^source-s01e\d{2}\.mp4$")
            self.assertEqual(episode["run"]["status"], "completed")
            self.assertEqual(episode["run"]["remote_cleanup"], "deletion_accepted")
            self.assertEqual(episode["run"]["prompt_tokens"] + episode["run"]["output_tokens"],
                             episode["run"]["total_tokens"])
            self.assertGreaterEqual(len(episode["events"]), 12)
            for event in episode["events"]:
                self.assertGreaterEqual(event["start_seconds"], 0)
                self.assertGreater(event["end_seconds"], event["start_seconds"])
                self.assertLessEqual(event["end_seconds"], source["duration_seconds"])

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
        for name in (*PAGES, "study.css", "styles.css", "demo.json"):
            self.assertIsNone(forbidden.search((WEB / name).read_text()), name)
        allowed_clips = {"cases/jockey-workflow/media/clip-001.mp4", "cases/jockey-workflow/media/clip-002.mp4", "cases/jockey-workflow/media/clip-003.mp4"}
        allowed_clips.update({'cases/gastrectomy-workflow/media/clip-001.mp4', 'cases/gastrectomy-workflow/media/clip-002.mp4', 'cases/gastrectomy-workflow/media/clip-003.mp4', 'cases/gastrectomy-workflow/media/clip-004.mp4'})
        allowed_clips.add('cases/gastrectomy-phase-retry/media/clip-001.mp4')
        actual_clips = {str(path.relative_to(WEB)) for path in WEB.rglob("*.mp4") if not path.is_relative_to(WEB / "dist")}
        self.assertEqual(actual_clips, allowed_clips)
        self.assertFalse(list(WEB.rglob("*.env")))
        words = " ".join(item["summary"] for item in self.data["segments"]).split()
        self.assertLess(len(words), 200)

    def test_local_assets_exist_and_whole_video_is_not_implied(self):
        for page in PAGES:
            html = (WEB / page).read_text()
            for match in re.findall(r'(?:src|href)="([^"#][^"]*)"', html):
                url = urlsplit(match)
                if not url.scheme:
                    target = WEB / url.path.lstrip('/') if url.path.startswith('/') else (WEB / page).parent / url.path
                    if url.path.endswith('/'):
                        target /= 'index.html'
                    self.assertTrue(target.is_file(), f'{page}: {match}')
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
        benchmark = ' '.join((WEB / 'benchmark/index.html').read_text().split())
        self.assertIn('id="comparison-rows"', benchmark)
        self.assertIn('id="question-results"', benchmark)
        self.assertIn("paper row uses a different dataset", benchmark)
        self.assertIn("Missing values are not zero", benchmark)
        self.assertIn("The current three-question pilot checks visible events", benchmark)

    def test_primary_navigation_and_live_form_contract(self):
        for page in PAGES:
            links = Navigation((WEB / page).read_text()).links
            self.assertEqual([(link['href'], link['text'].strip()) for link in links],
                             [('/', 'Overview'), ('/library/', 'Library'), ('/benchmark/', 'Benchmark'), ('/analyze/', 'Live demo')])
            current = [link for link in links if 'aria-current' in link]
            self.assertEqual(len(current), 1, page)
            expected = ('/library/' if page.startswith(('library/', 'documentary/', 'tracer/', 'features/', 'sources/', 'cases/'))
                        else '/benchmark/' if page.startswith('benchmark/') else '/analyze/' if page.startswith('analyze/') else '/')
            self.assertEqual(current[0]['href'], expected)
            self.assertEqual(current[0]['aria-current'], 'location' if page.startswith(('documentary/', 'tracer/', 'features/', 'sources/', 'cases/')) else 'page')
        live = (WEB / 'analyze/index.html').read_text()
        ids = set(re.findall(r'\bid="([^"]+)"', live))
        self.assertTrue({'unlock-form', 'access-code', 'analysis-form', 'video-file', 'question', 'rights',
                         'start', 'source-video', 'resume', 'finish-upload', 'cancel', 'download', 'answer'} <= ids)
        self.assertNotIn('id="media-kind"', live)
        self.assertIn('id="workflow-steps"', live)
        self.assertIn('id="live-inspection"', live)
        self.assertIn('Focus for the whole-video review', live)

    def test_library_pairs_local_video_with_saved_results(self):
        page = (WEB / 'library/index.html').read_text()
        app = (WEB / 'library/app.js').read_text()
        ids = set(re.findall(r'\bid="([^"]+)"', page))
        self.assertTrue({'episodeShelf', 'episodeDetail', 'libraryVideo', 'libraryProtected', 'eventList',
                         'libraryAvailabilityTitle', 'libraryAvailabilityDetail',
                         'libraryReport', 'downloadResult', 'timelineLink'} <= ids)
        self.assertIn("fetch('/tracer/season.json')", app)
        self.assertIn("['127.0.0.1', 'localhost']", app)
        self.assertIn('renderAnalysis', app)
        self.assertNotIn('innerHTML', app)

    def test_overview_reads_source_catalog_and_preserves_timeline_renderer(self):
        page = (WEB / 'index.html').read_text()
        self.assertIn('id="source-cards"', page)
        self.assertIn('src="/cases/catalog.js"', page)
        self.assertIn('Video', page)
        self.assertIn('Clips', page)
        self.assertIn('Frames & crops', page)
        app = (WEB / 'cases/app.js').read_text()
        self.assertIn("../documentary/events.mjs", app)
        self.assertIn('decoded_source_seconds', app)
        self.assertNotIn('innerHTML', app)
        self.assertNotIn('FUBVuvstPCs', page)

    def test_build_publishes_only_reviewed_assets(self):
        # A stale output must not survive a new deployment.
        output = WEB / "dist"
        output.mkdir(exist_ok=True)
        (output / "stale-private-trace.json").write_text("test sentinel")
        subprocess.run(["node", str(WEB / "build.mjs")], check=True, capture_output=True)
        expected = {"index.html", "styles.css", "study.css", "demo.json", "assets/mark.svg", "assets/shell.js", "benchmark/index.html",
                    "library/index.html", "library/styles.css", "library/app.js",
                    "benchmark/app.js", "benchmark/timeline.js", "benchmark/timeline.css", "benchmark/jockey/timeline.json",
                    "cases/index.html", "cases/catalog.js", "cases/model.mjs", "cases/app.js", "cases/styles.css", "cases/catalog.json",
                    "benchmark/results.json",
                    "benchmark/jockey/comparison.json",
                    "benchmark/jockey/provenance.json",
                    "benchmark/jockey/q0-direct_argon.json",
                    "benchmark/jockey/q0-tracer_argon.json",
                    "benchmark/jockey/q0-tracer_recursive.json",
                    "benchmark/jockey/q1-direct_argon.json",
                    "benchmark/jockey/q1-tracer_argon.json",
                    "benchmark/jockey/q1-tracer_recursive.json",
                    "benchmark/jockey/q2-direct_argon.json",
                    "benchmark/jockey/q2-tracer_argon.json",
                    "benchmark/jockey/q2-tracer_recursive.json",
                    "cases/gastrectomy-inspection/analysis.json",
                    "cases/gastrectomy-inspection/provenance.json",
                    "cases/gastrectomy-inspection/images/clip-001-frame-00.png",
                    "cases/gastrectomy-inspection/images/clip-001-frame-01.png",
                    "cases/gastrectomy-inspection/images/clip-001-crop.png",
                    "cases/gastrectomy/analysis.json",
                    "cases/jockey-inspection/analysis.json",
                    "cases/jockey-inspection/images/clip-001-crop.png",
                    "cases/jockey-inspection/images/clip-001-frame-00.png",
                    "cases/jockey-inspection/images/clip-001-frame-01.png",
                    "cases/jockey-inspection/images/clip-002-crop.png",
                    "cases/jockey-inspection/images/clip-002-frame-00.png",
                    "cases/jockey-inspection/images/clip-002-frame-01.png",
                    "cases/jockey-inspection/images/clip-003-crop.png",
                    "cases/jockey-inspection/images/clip-003-frame-00.png",
                    "cases/jockey-inspection/images/clip-003-frame-01.png",
                    "analyze/index.html", "analyze/styles.css", "analyze/app.js",
                    "features/index.html", "features/app.js", "features/features.json", "sources/index.html",
                    "tracer/index.html", "tracer/styles.css", "tracer/app.js", "tracer/source-time.mjs",
                    "tracer/timeline.mjs", "tracer/demo.json", "tracer/whole-video.json", "tracer/season.json", "tracer/provenance.json", "tracer/LICENSE.txt",
                    "documentary/index.html", "documentary/styles.css", "documentary/app.js",
                    "documentary/model.mjs", "documentary/events.mjs", "documentary/provenance.json", "documentary/analysis.json",
                    "assets/state.mjs", "assets/marked.esm.js", "assets/purify.es.mjs",
                    "assets/vendor/marked-LICENSE", "assets/vendor/DOMPurify-LICENSE",
                    "assets/vendor/DOMPurify-LICENSE-MPL", "assets/vendor/README.md"}
        expected.update({
            'cases/jockey-workflow/analysis.json',
            'cases/jockey-workflow/images/clip-001-crop.png',
            'cases/jockey-workflow/images/clip-001-frame-00.png',
            'cases/jockey-workflow/images/clip-001-frame-01.png',
            'cases/jockey-workflow/images/clip-002-crop.png',
            'cases/jockey-workflow/images/clip-002-frame-00.png',
            'cases/jockey-workflow/images/clip-002-frame-01.png',
            'cases/jockey-workflow/images/clip-003-crop.png',
            'cases/jockey-workflow/images/clip-003-frame-00.png',
            'cases/jockey-workflow/images/clip-003-frame-01.png',
            'cases/jockey-workflow/media/clip-001.mp4',
            'cases/jockey-workflow/media/clip-002.mp4',
            'cases/jockey-workflow/media/clip-003.mp4',
            'benchmark/jockey/quality-review.json'})
        expected.update({
            'cases/gastrectomy-workflow/analysis.json',
            'cases/gastrectomy-workflow/images/clip-001-crop-00.png',
            'cases/gastrectomy-workflow/images/clip-001-crop-01.png',
            'cases/gastrectomy-workflow/images/clip-001-crop-02.png',
            'cases/gastrectomy-workflow/images/clip-001-crop-03.png',
            'cases/gastrectomy-workflow/images/clip-001-frame-00.png',
            'cases/gastrectomy-workflow/images/clip-001-frame-01.png',
            'cases/gastrectomy-workflow/images/clip-001-frame-02.png',
            'cases/gastrectomy-workflow/images/clip-001-frame-03.png',
            'cases/gastrectomy-workflow/images/clip-003-crop-00.png',
            'cases/gastrectomy-workflow/images/clip-003-crop-01.png',
            'cases/gastrectomy-workflow/images/clip-003-crop-02.png',
            'cases/gastrectomy-workflow/images/clip-003-crop-03.png',
            'cases/gastrectomy-workflow/images/clip-003-frame-00.png',
            'cases/gastrectomy-workflow/images/clip-003-frame-01.png',
            'cases/gastrectomy-workflow/images/clip-003-frame-02.png',
            'cases/gastrectomy-workflow/images/clip-003-frame-03.png',
            'cases/gastrectomy-workflow/images/clip-004-crop-00.png',
            'cases/gastrectomy-workflow/images/clip-004-crop-01.png',
            'cases/gastrectomy-workflow/images/clip-004-crop-02.png',
            'cases/gastrectomy-workflow/images/clip-004-crop-03.png',
            'cases/gastrectomy-workflow/images/clip-004-frame-00.png',
            'cases/gastrectomy-workflow/images/clip-004-frame-01.png',
            'cases/gastrectomy-workflow/images/clip-004-frame-02.png',
            'cases/gastrectomy-workflow/images/clip-004-frame-03.png',
            'cases/gastrectomy-workflow/media/clip-001-frame-00.gif',
            'cases/gastrectomy-workflow/media/clip-001-frame-01.gif',
            'cases/gastrectomy-workflow/media/clip-001-frame-02.gif',
            'cases/gastrectomy-workflow/media/clip-001-frame-03.gif',
            'cases/gastrectomy-workflow/media/clip-001.mp4',
            'cases/gastrectomy-workflow/media/clip-002.mp4',
            'cases/gastrectomy-workflow/media/clip-003-frame-00.gif',
            'cases/gastrectomy-workflow/media/clip-003-frame-01.gif',
            'cases/gastrectomy-workflow/media/clip-003-frame-02.gif',
            'cases/gastrectomy-workflow/media/clip-003-frame-03.gif',
            'cases/gastrectomy-workflow/media/clip-003.mp4',
            'cases/gastrectomy-workflow/media/clip-004-frame-00.gif',
            'cases/gastrectomy-workflow/media/clip-004-frame-01.gif',
            'cases/gastrectomy-workflow/media/clip-004-frame-02.gif',
            'cases/gastrectomy-workflow/media/clip-004-frame-03.gif',
            'cases/gastrectomy-workflow/media/clip-004.mp4'})
        expected.update({
            'cases/gastrectomy-phase-retry/analysis.json',
            'cases/gastrectomy-phase-retry/images/clip-001-crop-00.png',
            'cases/gastrectomy-phase-retry/images/clip-001-crop-01.png',
            'cases/gastrectomy-phase-retry/images/clip-001-crop-02.png',
            'cases/gastrectomy-phase-retry/images/clip-001-crop-03.png',
            'cases/gastrectomy-phase-retry/images/clip-001-frame-00.png',
            'cases/gastrectomy-phase-retry/images/clip-001-frame-01.png',
            'cases/gastrectomy-phase-retry/images/clip-001-frame-02.png',
            'cases/gastrectomy-phase-retry/images/clip-001-frame-03.png',
            'cases/gastrectomy-phase-retry/media/clip-001-frame-00.gif',
            'cases/gastrectomy-phase-retry/media/clip-001-frame-01.gif',
            'cases/gastrectomy-phase-retry/media/clip-001-frame-02.gif',
            'cases/gastrectomy-phase-retry/media/clip-001-frame-03.gif',
            'cases/gastrectomy-phase-retry/media/clip-001.mp4',
            'cases/gastrectomy-phase-retry/provenance.json'})
        actual = {str(path.relative_to(output)) for path in output.rglob("*") if path.is_file()}
        self.assertEqual(actual, expected)
        for name in expected:
            if (WEB / name).is_file() and name not in {'analyze/app.js', 'tracer/app.js', 'library/app.js'}:
                self.assertEqual((output / name).read_bytes(), (WEB / name).read_bytes())
            if name.endswith(('.json', '.html', '.js', '.mjs')):
                forbidden = re.search(r'/Users/|AIza[0-9A-Za-z_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/]{32,}', (output / name).read_text())
                self.assertIsNone(forbidden, f'Private data found in {name}')


if __name__ == "__main__":
    unittest.main()
