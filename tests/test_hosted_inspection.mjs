import test from "node:test";
import assert from "node:assert/strict";
import { inspectionFromHosted } from "../web/analyze/inspection.mjs";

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
