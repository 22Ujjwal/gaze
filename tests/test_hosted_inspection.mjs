import test from "node:test";
import assert from "node:assert/strict";
import { inspectionFromHosted } from "../web/analyze/inspection.mjs";
import { statusLabel } from "../web/cases/model.mjs";

const fixture = () => ({
  job_id: "job-1",
  workflow: "parallel_inspection",
  status: "completed",
  media_retained: true,
  usage: {
    reported_total_tokens: 1234,
    generation_attempts: 4,
    usage_complete: true,
  },
  tasks: [
    {
      id: "whole",
      kind: "whole_video",
      status: "completed",
      result: { summary: "Saved first pass." },
    },
    {
      id: "clip-01",
      kind: "clip",
      status: "completed",
      source_start_seconds: 100,
      source_end_seconds: 130,
      result: {
        observations: [
          {
            start_seconds: 2,
            end_seconds: 4,
            visible_actions: ["Visible movement"],
            uncertainty: "Unknown purpose.",
          },
        ],
        keyframes: [{ clip_seconds: 3, visible_reason: "Inspect the source." }],
      },
    },
    {
      id: "frames-clip-01",
      kind: "frames",
      clip_id: "clip-01",
      status: "completed",
      result: {
        frames: [
          {
            frame_index: 0,
            visible_description: "An actual frame.",
            region: { box_2d: [1, 2, 3, 4] },
          },
        ],
      },
    },
    {
      id: "crop-clip-01-00",
      kind: "crop",
      clip_id: "clip-01",
      status: "completed",
      result: {
        visible_description: "An actual crop.",
        not_established: ["No motion established."],
      },
    },
  ],
  artifacts: [
    {
      id: "clip-01",
      kind: "clip",
      clip_id: "clip-01",
      media_url: "/api/hosted/jobs/job-1/media/clip-01",
    },
    {
      id: "frame-clip-01-00",
      kind: "frame",
      clip_id: "clip-01",
      source_seconds: 103.04,
      requested_source_seconds: 103,
      width: 80,
      height: 60,
      media_url: "/api/hosted/jobs/job-1/media/frame-clip-01-00",
    },
    {
      id: "crop-clip-01-00",
      kind: "crop",
      clip_id: "clip-01",
      parent_artifact_id: "frame-clip-01-00",
      source_seconds: 103.04,
      media_url: "/api/hosted/jobs/job-1/media/crop-clip-01-00",
    },
  ],
});

test("hosted evidence binds actual task outputs to their source-clock media", () => {
  const result = inspectionFromHosted(fixture());
  const clip = result.clips[0];
  assert.equal(result.kind, "parallel_case_inspection");
  assert.equal(result.run.scored, false);
  assert.equal(clip.status, "completed");
  assert.equal(clip.observations[0].source_start_seconds, 102);
  assert.equal(clip.observations[0].source_end_seconds, 104);
  assert.equal(clip.frame_checks[0].decoded_source_seconds, 103.04);
  assert.equal(
    clip.frame_checks[0].image_observation.visible_description,
    "An actual frame.",
  );
  assert.equal(clip.crops[0].frame_index, 0);
  assert.equal(clip.crops[0].source_seconds, 103.04);
  assert.equal(
    clip.crops[0].observation.visible_description,
    "An actual crop.",
  );
  assert.equal(result.run.reported_tokens, 1234);
});

test("media is owner-relative, never another job or a provider URL, and disappears after deletion", () => {
  for (const href of [
    "https://provider.example/file",
    "/api/hosted/jobs/other/media/clip-01",
    "/api/hosted/jobs/job-1/media/clip-01?token=secret",
    "//evil.test/path",
  ]) {
    const data = fixture();
    data.artifacts[0].media_url = href;
    assert.equal(
      inspectionFromHosted(data).clips[0].media.clip.video_href,
      null,
    );
  }
  const data = fixture();
  data.media_retained = false;
  const clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.media.clip.video_href, null);
  assert.equal(clip.frame_checks[0].image_href, null);
  assert.equal(clip.crops[0].image_href, null);
  assert.equal(
    clip.frame_checks[0].image_observation.visible_description,
    "An actual frame.",
  );
});

test("uncompleted image stages remain pending or incomplete without fabricated observations", () => {
  const data = fixture();
  data.tasks[2].status = "running";
  data.tasks[2].result = null;
  let clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "running");
  assert.equal(clip.frame_checks[0].image_observation, null);
  data.tasks[2].status = "failed";
  clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "incomplete");
  assert.equal(clip.frame_checks[0].verification_status, "failed");
  data.artifacts[2].parent_artifact_id = "unknown";
  assert.equal(inspectionFromHosted(data).clips[0].crops.length, 0);
  assert.equal(inspectionFromHosted({ workflow: "one_pass" }), null);
});

test("a completed clip awaits frame-task expansion, matching the poll-22 task shape", () => {
  const data = fixture();
  data.status = "clips";
  const whole = data.tasks[0];
  const completedClip = data.tasks[1];
  completedClip.id = "clip-001";
  completedClip.result.keyframes = [3, 8, 12, 20].map((clip_seconds) => ({
    clip_seconds,
    visible_reason: "Inspect the recorded frame.",
  }));
  data.tasks = [
    completedClip,
    ...["running", "queued", "queued"].map((status, index) => ({
      id: `clip-00${index + 2}`,
      kind: "clip",
      status,
      source_start_seconds: 130 + index * 30,
      source_end_seconds: 160 + index * 30,
    })),
    whole,
  ];
  data.artifacts = [];
  const clips = inspectionFromHosted(data).clips;
  assert.equal(clips[0].status, "preparing");
  assert.equal(statusLabel(clips[0].status), "Preparing");
  assert.deepEqual(clips[0].frame_checks, []);
  assert.equal(clips[1].status, "running");
});

test("proposed regions await crop-task expansion without claiming no region", () => {
  const data = fixture();
  data.status = "frames";
  data.tasks = data.tasks.filter((task) => task.kind !== "crop");
  data.artifacts = data.artifacts.filter((asset) => asset.kind !== "crop");
  const clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "preparing");
  assert.equal(clip.crop_status, "preparing");
  assert.deepEqual(clip.crops, []);
  assert.deepEqual(
    clip.frame_checks[0].image_observation.region.box_2d,
    [1, 2, 3, 4],
  );
});

test("terminal jobs with missing expected frame or crop tasks are incomplete", () => {
  for (const status of [
    "completed",
    "incomplete",
    "failed",
    "cancelled",
    "budget_exceeded",
  ]) {
    const data = fixture();
    data.status = status;
    data.tasks = data.tasks.filter((task) => task.kind !== "crop");
    data.artifacts = data.artifacts.filter((asset) => asset.kind !== "crop");
    let clip = inspectionFromHosted(data).clips[0];
    assert.equal(clip.status, "incomplete", status);
    assert.equal(clip.crop_status, "incomplete", status);
    data.tasks = data.tasks.filter((task) => task.kind !== "frames");
    clip = inspectionFromHosted(data).clips[0];
    assert.equal(clip.status, "incomplete", status);
  }
});

test("a partial crop-task expansion remains preparing until all proposed regions have tasks", () => {
  const data = fixture();
  data.status = "crops";
  data.tasks[2].result.frames.push({
    frame_index: 1,
    region: { box_2d: [2, 3, 4, 5] },
  });
  const clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "preparing");
  assert.equal(clip.crop_status, "preparing");
});

test("completed clips with no proposed frames or regions remain completed", () => {
  const data = fixture();
  data.status = "clips";
  data.tasks = data.tasks.filter((task) => task.kind !== "crop");
  data.artifacts = data.artifacts.filter((asset) => asset.kind !== "crop");
  data.tasks[2].result.frames[0].region = null;
  let clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "completed");
  assert.equal(clip.crop_status, "no_region_proposed");
  data.tasks = data.tasks.filter((task) => task.kind !== "frames");
  data.tasks[1].result.keyframes = [];
  data.artifacts = [];
  clip = inspectionFromHosted(data).clips[0];
  assert.equal(clip.status, "completed");
});

test("failed related tasks take priority over pending expansion", () => {
  const data = fixture();
  data.status = "crops";
  data.tasks[3].status = "failed";
  data.tasks[2].result.frames.push({
    frame_index: 1,
    region: { box_2d: [2, 3, 4, 5] },
  });
  assert.equal(inspectionFromHosted(data).clips[0].status, "incomplete");
});

test("clip labels bind to the selected whole-video event ID, never nearby or unrelated events", () => {
  const data = fixture();
  data.tasks[0].result.events = [
    { id: "unrelated", summary: "Another procedure in an unrelated interval." },
    { id: "selected", summary: "Hands remove a retractor from the incision." },
  ];
  data.selection = { clips: [{ id: "clip-01", event_id: "selected" }] };
  const original = structuredClone(data);
  const clip = inspectionFromHosted(data).clips[0];
  assert.deepEqual(clip.source_event, data.tasks[0].result.events[1]);
  assert.equal(clip.id, "clip-01");
  assert.equal(clip.source_interval.start_seconds, 100);
  assert.deepEqual(data, original, "saved inputs must not be rewritten for labels");
  data.selection.clips[0].event_id = "not-in-index";
  assert.equal(inspectionFromHosted(data).clips[0].source_event, null);
  data.tasks[0].status = "incomplete";
  data.selection.clips[0].event_id = "selected";
  assert.equal(inspectionFromHosted(data).clips[0].source_event, null);
});
