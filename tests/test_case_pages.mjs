import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { createRequire } from "node:module";
import { renderSources } from "../web/cases/catalog.js";
import {
  renderComparison,
  renderEvidenceReview,
} from "../web/benchmark/app.js";
import { renderInspection } from "../web/cases/app.js";
import { safeHref, previewUrl, scoreLabel } from "../web/cases/model.mjs";
import { createDocumentaryTimeline } from "../web/documentary/events.mjs";
import { renderAnalysis } from "../live/assets/state.mjs";

const require = createRequire(new URL("../live/package.json", import.meta.url));
const { JSDOM } = require("jsdom");
const page = (name) =>
  readFileSync(new URL(`../web/${name}`, import.meta.url), "utf8");
const dom = (name) =>
  new JSDOM(page(name), {
    url: "https://example.test/",
    pretendToBeVisual: true,
  });
const rows = () => [
  {
    id: "direct_argon",
    label: "Direct Argon",
    status: "completed",
    score: { correct: 1, total: 1 },
    result_summary: "Saved synthetic answer.",
    usage: { answer_tokens: 20, index_tokens: null, total_tokens: 20 },
    questions: [
      {
        id: "q1",
        question: "Synthetic color sequence?",
        answer: "<script>attack()</script> Blue then red.",
        reference: "A",
        correct: true,
        citations: [
          {
            label: "0–3 seconds",
            url: "https://www.youtube.com/watch?v=Uc-VmUuK-No&t=0",
          },
          { label: "Bad link", url: "javascript:attack()" },
        ],
        usage: { total_tokens: 20 },
        trace: [
          {
            type: "video tool",
            summary: "<img src=x onerror=attack()> kept as text",
          },
        ],
      },
    ],
  },
  {
    id: "tracer_argon",
    label: "Argon + TRACER",
    status: "incomplete",
    score: { correct: 1, total: 1 },
    result_summary: "Incomplete saved attempt.",
    usage: { answer_tokens: null, index_tokens: 10, total_tokens: null },
  },
  {
    id: "paper_context",
    label: "Paper context",
    status: "completed",
    score: { correct: 61, total: 100 },
    result_summary: "A separate dataset.",
    usage: { total_tokens: 0 },
  },
  {
    id: "tracer_recursive",
    label: "Argon + TRACER + recursive inspection",
    status: "not_run",
    score: null,
    usage: { total_tokens: null },
  },
];

test("source cards render real source identifiers and do not invent an unrun timeline", () => {
  const instance = dom("index.html");
  const document = instance.window.document;
  renderSources(document.getElementById("source-cards"), {
    schema_version: 1,
    cases: [
      {
        id: "a",
        title: "Emergency test",
        kind: "documentary",
        status: "ready",
        source: {
          youtube_id: "Uc-VmUuK-No",
          url: "https://www.youtube.com/watch?v=Uc-VmUuK-No",
          duration_seconds: 7565.761,
        },
        summary: "Saved events.",
        timeline_href: "/cases/?case=a",
      },
      {
        id: "b",
        title: "Surgery <img src=x onerror=attack()>",
        kind: "operation",
        status: "source_only",
        source: { url: "https://jomi.com/article/336/example" },
        summary: "No analysis yet.",
      },
    ],
  });
  const cards = document.querySelectorAll(".source-card");
  assert.equal(cards.length, 2);
  assert.equal(
    cards[0].querySelector("iframe").src,
    "https://www.youtube-nocookie.com/embed/Uc-VmUuK-No",
  );
  assert.match(cards[0].textContent, /02:06:05.76/);
  assert.equal(
    cards[1].querySelectorAll("iframe,img,.primary-action").length,
    0,
  );
  assert.match(cards[1].textContent, /analysis not run/);
  assert.match(cards[1].textContent, /<img/);
  instance.window.close();
});

test("links reject active protocols, credential URLs and unapproved embed hosts", () => {
  for (const href of [
    "javascript:alert(1)",
    "data:text/html,bad",
    "//evil.test/a",
    "https://user:password@example.test/",
    "/\\evil.test/a",
    "https://example.test/a\n",
  ])
    assert.equal(safeHref(href), null);
  assert.equal(
    safeHref("/cases/?case=a#inspection"),
    "/cases/?case=a#inspection",
  );
  assert.equal(safeHref("#answers-direct_argon"), "#answers-direct_argon");
  assert.equal(previewUrl({ embed_url: "https://evil.test/embed" }), null);
  assert.equal(previewUrl({ youtube_id: "bad" }), null);
  assert.equal(
    previewUrl({ embed_url: "https://jomi.com/embed/336" }),
    "https://jomi.com/embed/336",
  );
  assert.equal(
    previewUrl({
      embed_url: "https://fast.wistia.net/embed/iframe/rzx9sgyctn",
    }),
    "https://fast.wistia.net/embed/iframe/rzx9sgyctn",
  );
  for (const url of [
    "https://fast.wistia.net.evil.test/embed/iframe/rzx9sgyctn",
    "https://fast.wistia.net/other/path",
    "https://user@fast.wistia.net/embed/iframe/rzx9sgyctn",
  ])
    assert.equal(previewUrl({ embed_url: url }), null);
});

test("four result rows distinguish paper context, unknown usage and incomplete scoring", () => {
  const instance = dom("benchmark/index.html");
  const document = instance.window.document;
  renderComparison(document, {
    title: "Fixture",
    paired: true,
    question_count: 1,
    reference_status: "Frozen synthetic reference",
    rows: rows(),
  });
  assert.equal(document.querySelectorAll("#comparison-rows tr").length, 4);
  const paper = document.querySelector("[data-arm=paper_context]");
  assert.match(paper.textContent, /Different dataset/);
  assert.doesNotMatch(paper.textContent, /61 \/ 100 correct/);
  const incomplete = document.querySelector("[data-arm=tracer_argon]");
  assert.match(incomplete.textContent, /Incomplete/);
  assert.match(incomplete.textContent, /Not reported/);
  assert.doesNotMatch(incomplete.textContent, /1 \/ 1 correct/);
  const unrun = document.querySelector("[data-arm=tracer_recursive]");
  assert.match(unrun.textContent, /Not run/);
  assert.match(unrun.textContent, /No run/);
  assert.equal(
    document.querySelectorAll("#question-results script,#question-results img")
      .length,
    0,
  );
  assert.equal(document.querySelectorAll('a[href^="javascript:"]').length, 0);
  assert.match(
    document.getElementById("question-results").textContent,
    /<script>attack/,
  );
  assert.match(
    document.getElementById("question-results").textContent,
    /Reference: A/,
  );
  assert.equal(
    document.querySelector('.evidence-links a[href^="#"]').getAttribute("href"),
    "#answers-direct_argon",
  );
  instance.window.close();
});

test("missing comparison rows and invalid denominators are not silently filled", () => {
  const instance = dom("benchmark/index.html");
  assert.throws(
    () =>
      renderComparison(instance.window.document, { rows: rows().slice(0, 3) }),
    /four/,
  );
  assert.throws(
    () =>
      renderComparison(instance.window.document, {
        rows: [...rows(), rows()[0]],
      }),
    /four/,
  );
  assert.equal(
    scoreLabel({
      id: "direct_argon",
      status: "completed",
      score: { correct: 1, total: 0 },
    }),
    "Not scored",
  );
  assert.equal(
    scoreLabel({
      id: "direct_argon",
      status: "not_run",
      score: { correct: 1, total: 1 },
    }),
    "Not run",
  );
  instance.window.close();
});

test("recursive usage exposes preparation and selection costs independently of the index", () => {
  const instance = dom("benchmark/index.html");
  const data = rows();
  data[3] = {
    ...data[3],
    status: "completed",
    usage: {
      answer_tokens: 10,
      index_tokens: 20,
      recursive_preparation_tokens: 30,
      first_pass_selection_tokens: 40,
      total_tokens: null,
      accounting_complete: false,
      prior_attempt_tokens: null,
      prior_attempt_unknown_count: 1,
      historical_attempts_complete: false,
      reported_component_tokens: 107,
      elapsed_seconds: 4.25,
    },
  };
  renderComparison(instance.window.document, { rows: data });
  const cell = instance.window.document.querySelector(
    "[data-arm=tracer_recursive] .usage-cell",
  );
  const text = cell.textContent;
  assert.equal(
    cell.querySelector(".method-usage").textContent,
    "Answering + method preparation60 tokens",
  );
  const accounting = cell.querySelector(".usage-details");
  assert.equal(accounting.open, false);
  assert.equal(
    accounting.querySelector("summary").textContent,
    "Full accounting",
  );
  assert.match(accounting.textContent, /First-pass selection context40/);
  assert.match(text, /TRACER index20/);
  assert.match(text, /Clip \/ frame \/ crop preparation30/);
  assert.match(text, /First-pass selection context40/);
  assert.match(text, /TotalNot reported/);
  assert.match(text, /Prior discovery attemptsNot reported/);
  assert.match(text, /Reported subtotal107/);
  assert.match(text, /1 prior discovery attempt\(s\) have unknown usage/);
  assert.match(text, /Accounting incomplete/);
  assert.match(text, /4.25 s · answering wall time/);
  assert.doesNotMatch(text, /reported wall time/);
  instance.window.close();
});

test("primary method usage stays unknown if any required component is missing or invalid", () => {
  const instance = dom("benchmark/index.html");
  const document = instance.window.document;
  const complete = {
    answer_tokens: 10,
    index_tokens: 0,
    recursive_preparation_tokens: 0,
    first_pass_selection_tokens: 900,
    total_tokens: 910,
  };
  for (const key of [
    "answer_tokens",
    "index_tokens",
    "recursive_preparation_tokens",
  ]) {
    for (const missing of [undefined, null, NaN, -1, "10", true]) {
      const data = rows();
      data[0].usage = { ...complete, [key]: missing };
      renderComparison(document, { rows: data });
      assert.equal(
        document.querySelector("[data-arm=direct_argon] .method-usage strong")
          .textContent,
        "Not reported",
      );
    }
  }
  const data = rows();
  data[0].usage = complete;
  renderComparison(document, { rows: data });
  const cell = document.querySelector("[data-arm=direct_argon] .usage-cell");
  assert.equal(
    cell.querySelector(".method-usage strong").textContent,
    "10 tokens",
  );
  assert.equal(cell.querySelector(".usage-details").open, false);
  assert.match(
    cell.querySelector(".usage-details").textContent,
    /First-pass selection context900/,
  );
  assert.match(cell.querySelector(".usage-details").textContent, /Total910/);
  instance.window.close();
});

test("frozen options and collapsed actual tool I/O remain safe and preserve values", () => {
  const instance = dom("benchmark/index.html");
  const document = instance.window.document;
  const data = rows();
  data[0].questions[0].options = {
    B: "<img src=x onerror=attack()>",
    A: "The second displayed option",
  };
  data[0].questions[0].trace = [
    {
      type: "get_case_inspection",
      input: { clip_index: 0, question: "<script>attack()</script>" },
      output: {
        observations: ["Visible movement"],
        available: false,
        count: 0,
        missing: null,
      },
    },
    {
      type: "text_output",
      input: null,
      output:
        "## Visible evidence\n\n**Reported** <img src=x onerror=attack()> [unsafe](javascript:attack())",
    },
    { type: "missing_output", input: {} },
  ];
  renderComparison(document, { rows: data }, renderAnalysis);
  const options = [...document.querySelectorAll(".question-options li")];
  assert.equal(options[0].textContent, "B. <img src=x onerror=attack()>");
  assert.equal(options[1].textContent, "A. The second displayed option");
  const steps = document.querySelectorAll(".tool-step");
  assert.equal(steps.length, 3);
  assert.equal(steps[0].open, false);
  assert.equal(steps[1].open, false);
  assert.deepEqual(
    JSON.parse(steps[0].querySelector(".tool-input").textContent),
    { clip_index: 0, question: "<script>attack()</script>" },
  );
  assert.deepEqual(
    JSON.parse(steps[0].querySelector(".tool-output").textContent),
    {
      observations: ["Visible movement"],
      available: false,
      count: 0,
      missing: null,
    },
  );
  assert.equal(steps[1].querySelector(".tool-input").textContent, "null");
  assert.equal(
    steps[1].querySelector(".tool-output h2").textContent,
    "Visible evidence",
  );
  assert.equal(
    steps[1].querySelector(".tool-output strong").textContent,
    "Reported",
  );
  assert.match(steps[2].textContent, /No output was recorded/);
  assert.equal(
    document.querySelectorAll(
      '#question-results script,#question-results img,#question-results a[href^="javascript:"]',
    ).length,
    0,
  );
  instance.window.close();
});

test("inspection uses original decoded time, preserves no-crop outcome and does not fabricate pixels", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const seeks = [];
  const fixture = {
    schema_version: 1,
    kind: "case_video_inspection",
    status: "completed",
    source: { url: "https://example.test/source", case_id: "case-a" },
    run: {
      generation_slots_started: 2,
      reported_tokens: 500,
      usage_complete: false,
      scored: false,
    },
    clips: [
      {
        id: "clip-1",
        status: "completed",
        source_interval: { start_seconds: 1000, end_seconds: 1010 },
        observations: [
          {
            source_start_seconds: 1001,
            source_end_seconds: 1002,
            view: "<img src=x onerror=attack()>",
            visible_actions: ["Synthetic hand action"],
            audible_or_narrated: [],
            on_screen_text: [],
            uncertainty: "Ambiguous.",
          },
        ],
        frame_checks: [
          {
            frame_index: 0,
            video_proposal: {
              clip_seconds: 1.05,
              visible_reason: "Inspect the hand.",
            },
            requested_source_seconds: 1001.05,
            decoded_source_seconds: 1001.08,
            decoded_clip_seconds: 1.08,
            sha256: "abc",
            width: 100,
            height: 100,
            image_observation: {
              visible_description: "An interview cutaway.",
              manual_action_visible: false,
              region: null,
              uncertainty: "No manual action.",
            },
            verification_status: "frame_model_reports_no_manual_action",
          },
        ],
        crop_status: "no_region_proposed",
        crop_analysis: null,
        stages: [{ role: "frames", status: "completed", reported_tokens: 500 }],
      },
    ],
  };
  renderInspection(document.getElementById("inspection-output"), fixture, {
    onSeek: (value) => seeks.push(value),
  });
  assert.equal(
    document.querySelector(".clip-card").getAttribute("aria-pressed"),
    "true",
  );
  assert.equal(document.querySelectorAll(".clip-workspace").length, 1);
  assert.equal(document.querySelector(".observation-details").open, false);
  assert.ok(
    document
      .querySelector(".evidence-gallery")
      .compareDocumentPosition(document.querySelector(".observation-details")) &
      instance.window.Node.DOCUMENT_POSITION_FOLLOWING,
  );
  assert.match(
    document.getElementById("inspection-output").textContent,
    /Accounting incomplete/,
  );
  assert.match(
    document.getElementById("inspection-output").textContent,
    /no_region_proposed/,
  );
  assert.equal(document.querySelectorAll("#inspection-output img").length, 0);
  assert.match(
    document.getElementById("inspection-output").textContent,
    /Image is not published here/,
  );
  document.querySelector(".selected-evidence .timestamp").click();
  assert.equal(seeks.at(-1), 1001.08);
  document.querySelector(".inspection-observation .timestamp").click();
  assert.equal(seeks.at(-1), 1001);
  assert.equal(
    document.querySelectorAll("#inspection-output script").length,
    0,
  );
  instance.window.close();
});

test("selecting a clip replaces the workspace and never invents a playable excerpt", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const seeks = [];
  const clip = (id, start) => ({
    id,
    status: "completed",
    source_interval: { start_seconds: start, end_seconds: start + 10 },
    observations: [],
    frame_checks: [],
    crop_analysis: null,
    crop_status: "no_keyframe_proposed",
    stages: [],
  });
  renderInspection(
    document.getElementById("inspection-output"),
    {
      schema_version: 1,
      kind: "case_video_inspection",
      status: "completed",
      run: { scored: false },
      clips: [clip("clip-001", 10), clip("clip-002", 30)],
    },
    { onSeek: (value) => seeks.push(value) },
  );
  const cards = document.querySelectorAll(".clip-card");
  assert.equal(cards[0].getAttribute("aria-pressed"), "true");
  assert.equal(cards[1].getAttribute("aria-pressed"), "false");
  cards[1].click();
  assert.equal(cards[0].getAttribute("aria-pressed"), "false");
  assert.equal(cards[1].getAttribute("aria-pressed"), "true");
  assert.equal(
    document.querySelector(".selected-clip-heading h3").textContent,
    "Clip 2",
  );
  assert.equal(document.querySelectorAll(".clip-workspace video").length, 0);
  document.querySelector(".clip-source-link").click();
  assert.equal(seeks.at(-1), 30);
  assert.equal(document.querySelector(".inspection-audit").open, false);
  instance.window.close();
});

test("version two gallery pairs real frames and crops and preserves measured playback clocks", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const frame = {
    frame_index: 0,
    decoded_source_seconds: 101.0009,
    image_href: "/frames/actual.png",
    image_observation: {
      visible_description: "Visible instrument.",
      uncertainty: "Type unclear.",
    },
  };
  const crop = {
    frame_index: 0,
    source_seconds: 101.0009,
    image_href: "/frames/crop.png",
    observation: {
      visible_description: "Actual cropped pixels.",
      not_established: ["A still cannot prove movement."],
    },
  };
  renderInspection(document.getElementById("inspection-output"), {
    schema_version: 2,
    kind: "parallel_case_inspection",
    status: "completed",
    run: { scored: false },
    clips: [
      {
        id: "clip-001",
        status: "completed",
        source_interval: { start_seconds: 100, end_seconds: 110 },
        source_excerpt: { source_offset_seconds: 100.0009 },
        media: { clip: { video_href: "/clips/actual.mp4" } },
        frame_checks: [frame],
        crops: [crop],
        observations: [],
        stages: [],
      },
    ],
  });
  const video = document.querySelector(".clip-playback video");
  assert.equal(video.getAttribute("src"), "/clips/actual.mp4");
  assert.equal(video.autoplay, false);
  video.currentTime = 1;
  video.dispatchEvent(new instance.window.Event("timeupdate"));
  assert.match(document.querySelector(".clip-clock").textContent, /00:01:41/);
  const thumbs = document.querySelectorAll(".evidence-thumb");
  assert.equal(thumbs.length, 2);
  assert.equal(
    document.querySelector(".selected-evidence img").getAttribute("src"),
    "/frames/actual.png",
  );
  thumbs[1].click();
  assert.equal(
    document.querySelector(".selected-evidence img").getAttribute("src"),
    "/frames/crop.png",
  );
  assert.match(
    document.querySelector(".selected-evidence").textContent,
    /A still cannot prove movement/,
  );
  const finding = document.querySelector(".finding-toggle");
  assert.equal(finding.getAttribute("aria-expanded"), "false");
  finding.click();
  assert.equal(finding.getAttribute("aria-expanded"), "true");
  assert.equal(
    document.querySelector(".image-finding").dataset.expanded,
    "true",
  );
  assert.equal(thumbs[1].getAttribute("aria-pressed"), "true");
  assert.equal(thumbs[0].getAttribute("aria-pressed"), "false");
  assert.equal(document.querySelector(".observation-details").open, false);
  instance.window.close();
});

test("new case page runs the unchanged upstream-derived timeline and seeks final source interval", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const seeks = [];
  const data = {
    source: { duration_seconds: 100 },
    analysis: {
      patient_threads: [{ id: "one", label: "Synthetic case" }],
      events: [
        {
          id: "final",
          thread_id: "one",
          start_seconds: 99,
          end_seconds: 100,
          category: "transition",
          summary: "Final synthetic interval.",
          uncertainty: "",
        },
      ],
    },
  };
  const timeline = createDocumentaryTimeline({
    data,
    document,
    onSeek: (seconds) => seeks.push(seconds),
    onSelect: () => {},
  });
  const row = document.querySelector("#manualEventsTableBody tr");
  row.dispatchEvent(
    new instance.window.KeyboardEvent("keydown", {
      key: "Enter",
      bubbles: true,
    }),
  );
  assert.equal(seeks.at(-1), 99);
  assert.equal(document.getElementById("viewEnd").textContent, "00:01:40");
  timeline.applyFilters({ search: "no such observation" });
  assert.equal(document.getElementById("noMatches").hidden, false);
  instance.window.close();
});

test("evidence review preserves actual quotes as safe text without changing scoring", () => {
  const instance = dom("benchmark/index.html");
  const document = instance.window.document;
  const container = document.getElementById("evidence-review-body");
  const review = {
    schema_version: 1,
    kind: "exploratory_evidence_review",
    scores_changed: false,
    scope: "Selected after reviewing saved output.",
    findings: [
      {
        title: "Check this claim",
        quote: "<img src=x onerror=attack()>",
        assessment: "This clinical state is unverified.",
        source_href: "javascript:attack()",
        record_href: "/benchmark/saved.json",
        effect_on_score: "The original score is unchanged.",
      },
    ],
  };
  renderEvidenceReview(container, review);
  assert.equal(
    container.querySelector("blockquote").textContent,
    "<img src=x onerror=attack()>",
  );
  assert.equal(
    container.querySelectorAll('img,script,a[href^="javascript:"]').length,
    0,
  );
  assert.equal(
    container.querySelector("a").getAttribute("href"),
    "/benchmark/saved.json",
  );
  assert.match(container.textContent, /Needs review · scores unchanged/);
  assert.throws(
    () => renderEvidenceReview(container, { ...review, scores_changed: true }),
    /Unsupported/,
  );
  instance.window.close();
});

test("a refreshed inspection keeps selected clip, image and source playback position", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  instance.window.HTMLMediaElement.prototype.pause = function () {};
  const clip = (id) => ({
    id,
    status: "running",
    source_interval: { start_seconds: 100, end_seconds: 120 },
    media: { clip: { video_href: `/${id}.mp4` } },
    frame_checks: [
      { frame_index: 0, decoded_source_seconds: 102, image_href: `/${id}.png` },
    ],
    crops: [],
    observations: [],
  });
  const data = {
    schema_version: 2,
    kind: "parallel_case_inspection",
    status: "running",
    run: {},
    clips: [clip("one"), clip("two")],
  };
  const container = document.getElementById("inspection-output");
  let view = renderInspection(container, data);
  view.selectClip(1);
  container.querySelector("video").currentTime = 7.5;
  view = renderInspection(container, data, { viewState: view.getState() });
  const video = container.querySelector("video");
  Object.defineProperty(video, "duration", { value: 20 });
  video.dispatchEvent(new instance.window.Event("loadedmetadata"));
  assert.equal(view.getState().clipId, "two");
  assert.equal(video.currentTime, 7.5);
  assert.equal(
    container.querySelectorAll(".clip-card")[1].getAttribute("aria-pressed"),
    "true",
  );
  instance.window.close();
});

test("an older inspection fetch cannot replace the newly selected case", async (t) => {
  const instance = new JSDOM(page("cases/index.html"), {
    url: "https://example.test/cases/",
    runScripts: "outside-only",
  });
  t.after(() => instance.window.close());
  const w = instance.window;
  let resolveOld;
  const old = new Promise((resolve) => {
    resolveOld = resolve;
  });
  const inspection = (start) => ({
    schema_version: 1,
    kind: "case_video_inspection",
    status: "completed",
    run: {},
    clips: [
      {
        id: "clip-1",
        status: "completed",
        source_interval: { start_seconds: start, end_seconds: start + 10 },
        frame_checks: [],
        observations: [],
      },
    ],
  });
  w.fetch = async (href) => ({
    ok: true,
    json: async () =>
      href === "/cases/catalog.json"
        ? {
            schema_version: 1,
            cases: [
              {
                id: "fixture",
                title: "Fixture",
                source: {
                  url: "https://example.test/source",
                  duration_seconds: 100,
                },
                inspections: [
                  { case_id: "old", label: "Old", href: "/old.json" },
                  { case_id: "new", label: "New", href: "/new.json" },
                ],
              },
            ],
          }
        : href === "/old.json"
          ? old
          : inspection(20),
  });
  const bundle = await build({
    entryPoints: [
      fileURLToPath(new URL("../web/cases/app.js", import.meta.url)),
    ],
    bundle: true,
    write: false,
    format: "iife",
    platform: "browser",
  });
  w.eval(bundle.outputFiles[0].text);
  const until = async (condition) => {
    for (let i = 0; i < 100; i++) {
      if (condition()) return;
      await new Promise((resolve) => setImmediate(resolve));
    }
    assert.fail("Inspection did not settle");
  };
  const picker = w.document.getElementById("inspection-picker");
  await until(() => picker.options.length === 2);
  picker.value = "new";
  picker.dispatchEvent(new w.Event("change"));
  await until(() =>
    w.document.querySelector(".clip-card")?.textContent.includes("00:00:20"),
  );
  resolveOld(inspection(10));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(picker.value, "new");
  assert.match(w.document.querySelector(".clip-card").textContent, /00:00:20/);
  assert.doesNotMatch(
    w.document.querySelector(".clip-card").textContent,
    /00:00:10/,
  );
  assert.equal(
    w.document.querySelector('#inspection-output a[href="/new.json"]')
      .textContent,
    "Open saved evidence JSON",
  );
});

test("attempt selects a retry without changing the case timeline or original default", async (t) => {
  const bundle = await build({
    entryPoints: [fileURLToPath(new URL("../web/cases/app.js", import.meta.url))],
    bundle: true, write: false, format: "iife", platform: "browser",
  });
  for (const [attempt, expected, start] of [
    ["phase-02-retry", "phase-02-retry", 30],
    ["", "case-01", 10],
    ["unknown", "case-01", 10],
  ]) {
    const instance = new JSDOM(page("cases/index.html"), {
      url: `https://example.test/cases/?case=fixture&story=case-01&attempt=${attempt}#inspection`,
      runScripts: "outside-only",
      pretendToBeVisual: true,
    });
    t.after(() => instance.window.close());
    const w = instance.window;
    w.HTMLElement.prototype.scrollIntoView = () => {};
    const reads = [];
    w.fetch = async (href) => {
      reads.push(href);
      return { ok: true, json: async () => href === "/cases/catalog.json" ? {
        schema_version: 1,
        cases: [{ id: "fixture", title: "Fixture", source: {
          url: "https://example.test/source", duration_seconds: 100,
        }, analysis_href: "/timeline.json", inspections: [
          { case_id: "case-01", label: "Original", href: "/original.json" },
          { id: "phase-02-retry", case_id: "case-01", label: "Retry", href: "/retry.json" },
        ] }],
      } : href === "/timeline.json" ? {
        source: { duration_seconds: 100 },
        analysis: { patient_threads: [{ id: "case-01", label: "Case 1" }], events: [
          { id: "event-1", thread_id: "case-01", start_seconds: 1, end_seconds: 5,
            category: "procedure", summary: "Visible action", uncertainty: "Fixture." },
        ] },
      } : {
        schema_version: 2, kind: "parallel_case_inspection", status: "completed", run: {},
        clips: [{ id: "clip-001", status: "completed", source_interval: {
          start_seconds: href === "/retry.json" ? 30 : 10,
          end_seconds: href === "/retry.json" ? 40 : 20,
        }, frame_checks: [], observations: [] }],
      } };
    };
    w.eval(bundle.outputFiles[0].text);
    for (let i = 0; i < 100 && !w.document.querySelector(".clip-card"); i++)
      await new Promise((resolve) => setImmediate(resolve));
    const picker = w.document.getElementById("inspection-picker");
    assert.deepEqual([...picker.options].map((option) => option.value), ["case-01", "phase-02-retry"]);
    assert.equal(picker.value, expected);
    assert.equal(w.document.getElementById("eventSearch").value, "case-01");
    assert.equal(w.document.querySelectorAll("#manualEventsTableBody tr").length, 1);
    assert.match(w.document.querySelector(".clip-card").textContent, new RegExp(`00:00:${start}`));
    assert.ok(reads.includes(expected === "phase-02-retry" ? "/retry.json" : "/original.json"));
    assert.ok(!reads.includes(expected === "phase-02-retry" ? "/original.json" : "/retry.json"));
  }
});

test("saved evidence labels use source text, retain full findings, and skip publisher overlays", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const frameFinding = "Gloved hands hold a needle driver next to a suture thread, with the tissue edge and retractor visible in the same source frame.";
  const cropFinding = "The cropped region shows the needle tip beside the tissue edge and the adjoining suture thread.";
  const saved = {
    schema_version: 2, kind: "parallel_case_inspection", status: "completed", run: {},
    clips: [{
      id: "clip-persistent", status: "completed",
      source_interval: { start_seconds: 100, end_seconds: 130 },
      observations: [{
        source_start_seconds: 101, source_end_seconds: 106,
        on_screen_text: ["JOMI", "Accelerated Sequence", "11 Purse-String Suture for Esophageal Opening"],
        visible_actions: ["Hands guide a suture needle."], visible_staff_count: 2,
        staff_count_basis: "Two people are visible in this view; the rest of the room is off screen.",
      }],
      frame_checks: [{ frame_index: 0, decoded_source_seconds: 103.04, image_href: "/frame.png",
        image_observation: { visible_description: frameFinding },
        video_proposal: { visible_reason: "An earlier, unverified proposal." } }],
      crops: [{ frame_index: 0, source_seconds: 103.04, image_href: "/crop.png",
        observation: { visible_description: "A cropped source image.", added_visible_detail: [cropFinding] } }],
    }],
  };
  const original = structuredClone(saved);
  renderInspection(document.getElementById("inspection-output"), saved);
  const card = document.querySelector(".clip-card");
  assert.equal(card.dataset.clipId, "clip-persistent");
  assert.equal(document.querySelector(".selected-clip-heading h3").textContent,
    "11 Purse-String Suture for Esophageal Opening");
  assert.match(card.getAttribute("aria-label"), /On-screen text: 11 Purse-String/);
  assert.match(card.textContent, /00:01:40–00:02:10/);
  assert.doesNotMatch(card.textContent, /JOMI|Accelerated Sequence/);
  const thumbs = document.querySelectorAll(".evidence-thumb");
  assert.match(thumbs[0].textContent, /Gloved hands hold a needle/);
  assert.ok(thumbs[0].getAttribute("aria-label").includes(frameFinding));
  assert.doesNotMatch(thumbs[0].getAttribute("aria-label"), /earlier, unverified/);
  assert.match(thumbs[1].textContent, /Source crop 1/);
  assert.ok(thumbs[1].title.includes(cropFinding));
  thumbs[1].click();
  assert.match(document.querySelector(".selected-evidence figcaption").textContent, /Source crop 1/);
  assert.match(document.querySelector(".inspection-observations").textContent,
    /Visible staff in this view: 2.*Count basis: Two people are visible/);
  assert.ok([...document.querySelectorAll(".timestamp")].every((button) => button.hasAttribute("data-source-seek")));
  assert.deepEqual(saved, original);
  instance.window.close();
});

test("labels fall back to recorded visible actions and mark unverified frame proposals", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  const clip = {
    id: "clip-001", status: "running", source_interval: { start_seconds: 1, end_seconds: 9 },
    observations: [{ on_screen_text: ["JOMI", "Copyright", "Publisher logo"],
      visible_actions: ["Hands remove the metal retractor."], staff_count_basis: "Exact headcount is not established." }],
    frame_checks: [{ frame_index: 0, decoded_source_seconds: 3, image_href: "/source.png",
      video_proposal: { visible_reason: "Inspect the retractor removal." } }],
  };
  const data = { schema_version: 2, kind: "parallel_case_inspection", clips: [clip], run: {} };
  renderInspection(document.getElementById("inspection-output"), data);
  assert.equal(document.querySelector(".selected-clip-heading h3").textContent, "Hands remove the metal retractor.");
  assert.match(document.querySelector(".evidence-thumb").getAttribute("aria-label"), /Frame proposal: Inspect the retractor/);
  assert.match(document.querySelector(".selected-evidence figcaption").textContent, /Proposed view:/);
  assert.match(document.querySelector(".inspection-observations").textContent, /Visible staff in this view: Not established/);
  clip.source_event = { id: "recorded-event", summary: "A recorded overview event for this exact selected interval." };
  renderInspection(document.getElementById("inspection-output"), data);
  assert.equal(document.querySelector(".selected-clip-heading h3").textContent, clip.source_event.summary);
  instance.window.close();
});

test("a brief preceding chapter does not replace the repeatedly recorded phase title", () => {
  const instance = dom("cases/index.html");
  const document = instance.window.document;
  renderInspection(document.getElementById("inspection-output"), {
    schema_version: 2, kind: "parallel_case_inspection", run: {},
    clips: [{ id: "clip-003", source_interval: { start_seconds: 10, end_seconds: 20 },
      observations: [
        { on_screen_text: ["10 Esophageal Transection", "JOMI"] },
        { on_screen_text: ["11 Purse-String Suture", "JOMI"] },
        { on_screen_text: ["11 Purse-String Suture", "Accelerated Sequence"] },
      ] }],
  });
  assert.equal(document.querySelector(".selected-clip-heading h3").textContent, "11 Purse-String Suture");
  instance.window.close();
});
