import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import {
  originalSeconds,
  validateTimeline,
  renderSelectedActivity,
} from "../web/benchmark/timeline.js";

const require = createRequire(new URL("../live/package.json", import.meta.url));
const { JSDOM } = require("jsdom");

const segments = [
  {
    start_seconds: 0,
    end_seconds: 300,
    source_start_seconds: 288,
    source_end_seconds: 588,
  },
  {
    start_seconds: 300,
    end_seconds: 344,
    source_start_seconds: 588,
    source_end_seconds: 632,
  },
  {
    start_seconds: 344,
    end_seconds: 411,
    source_start_seconds: 2398,
    source_end_seconds: 2465,
  },
];
test("source mapping preserves exact discontinuity and final boundary", () => {
  assert.equal(originalSeconds(segments, 0), 288);
  assert.equal(originalSeconds(segments, 300), 588);
  assert.equal(originalSeconds(segments, 343.5), 631.5);
  assert.equal(originalSeconds(segments, 344), 2398);
  assert.equal(originalSeconds(segments, 411), 2465);
  assert.equal(originalSeconds(segments, 412), null);
  assert.equal(originalSeconds(segments, -1), null);
});
test("requires complete saved bins and safe source identifiers", () => {
  const data = {
    schema_version: 1,
    kind: "saved_benchmark_tracer_index",
    source: { youtube_id: "Uc-VmUuK-No", duration_seconds: 411 },
    activity_labels: Array(15).fill("label"),
    bins: [
      {
        start_seconds: 0,
        end_seconds: 411,
        bits: Array(15).fill(0),
        caption: "Saved caption",
      },
    ],
    composition: { segments },
  };
  assert.equal(validateTimeline(data), data);
  assert.throws(() =>
    validateTimeline({
      ...data,
      source: { ...data.source, youtube_id: "javascript:alert(1)" },
    }),
  );
  assert.throws(() =>
    validateTimeline({
      ...data,
      composition: { segments: segments.slice(0, 2) },
    }),
  );
  assert.throws(() =>
    validateTimeline({ ...data, bins: [{ ...data.bins[0], bits: [1] }] }),
  );
});

test("selected-bin text exposes all saved values at boundaries without interpreting zero as absence", () => {
  const instance = new JSDOM(
    readFileSync(
      new URL("../web/benchmark/index.html", import.meta.url),
      "utf8",
    ),
  );
  const document = instance.window.document;
  const data = JSON.parse(
    readFileSync(
      new URL("../web/benchmark/jockey/timeline.json", import.meta.url),
      "utf8",
    ),
  );
  for (const seconds of [0, 59.99, 60, data.source.duration_seconds]) {
    renderSelectedActivity(document, data, seconds);
    const bin =
      seconds === data.source.duration_seconds
        ? data.bins.at(-1)
        : data.bins.find(
            (item) =>
              seconds >= item.start_seconds && seconds < item.end_seconds,
          );
    const rows = [...document.querySelectorAll("#selected-activity-values tr")];
    assert.equal(rows.length, 15);
    rows.forEach((row, index) => {
      assert.equal(row.querySelector("th").scope, "row");
      assert.equal(
        row.querySelector("th").textContent,
        data.activity_labels[index].replaceAll("_", " "),
      );
      assert.equal(
        row.querySelector("td").textContent,
        bin.bits[index] ? "Predicted active (1)" : "Not labeled active (0)",
      );
    });
  }
  assert.equal(
    document.getElementById("selected-activity-range").textContent,
    "06:00–06:51",
  );
  data.activity_labels[0] = "<img src=x onerror=attack()>";
  renderSelectedActivity(document, data, 0);
  assert.equal(
    document.querySelectorAll(
      "#selected-activity-values img, #selected-activity-values script",
    ).length,
    0,
  );
  assert.match(
    document.getElementById("selected-activity-values").textContent,
    /<img/,
  );
  assert.match(
    document
      .getElementById("activity-values-note")
      .textContent.replace(/\s+/g, " ")
      .trim(),
    /does not establish absence/,
  );
  instance.window.close();
});
