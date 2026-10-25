import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { webcrypto, createHash } from "node:crypto";
import { build } from "esbuild";

const { JSDOM } = createRequire(
  new URL("../live/package.json", import.meta.url),
)("jsdom");
const html = await readFile(
  new URL("../web/analyze/index.html", import.meta.url),
  "utf8",
);
const bundle = await build({
  entryPoints: [
    fileURLToPath(new URL("../web/analyze/app.js", import.meta.url)),
  ],
  bundle: true,
  write: false,
  format: "iife",
  platform: "browser",
  plugins: [
    {
      name: "fake-upload",
      setup(build) {
        build.onResolve({ filter: /^@vercel\/blob\/client$/ }, () => ({
          path: "upload",
          namespace: "test",
        }));
        build.onLoad({ filter: /.*/, namespace: "test" }, () => ({
          contents:
            "export const upload = (...args) => window.testUpload(...args);",
        }));
      },
    },
  ],
});

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}
async function until(condition) {
  for (let i = 0; i < 100; i++) {
    if (condition()) return;
    await new Promise((resolve) => setImmediate(resolve));
  }
  assert.fail("Expected asynchronous UI condition was not reached");
}
function state(id, status, released = false) {
  return {
    job_id: id,
    status,
    stage: released ? "finished" : status,
    released,
    result: null,
    cleanup: {},
    question: null,
  };
}

async function harness(t, overrides = {}) {
  const dom = new JSDOM(html, {
    url: "https://argon-hospital.vercel.app/analyze/",
    runScripts: "outside-only",
  });
  t.after(() => dom.window.close());
  const w = dom.window,
    calls = [],
    uploads = [];
  Object.defineProperty(w.crypto, "subtle", { value: webcrypto.subtle });
  w.URL.createObjectURL = () => "blob:test-source";
  w.URL.revokeObjectURL = () => {};
  w.testUpload = (path, file, options) => {
    const pending = deferred();
    uploads.push({ path, file, options, ...pending });
    return pending.promise;
  };
  let next = 0;
  w.fetch = async (path, options = {}) => {
    const call = {
      path,
      method: options.method || "GET",
      headers: options.headers || {},
      body: options.body ? JSON.parse(options.body) : null,
    };
    calls.push(call);
    let data;
    if (path.endsWith("/config"))
      data = {
        authenticated: true,
        model: "gemini-4-argon",
        max_upload_bytes: 1000000,
        max_duration_seconds: 10800,
        ...overrides.config,
      };
    else if (path === "/api/hosted/active-job") data = overrides.activeJob || { job_id: null };
    else if (
      overrides.fetch &&
      (data = await overrides.fetch(call)) !== undefined
    ) {
      /* Override selected calls. */
    } else if (path === "/api/hosted/jobs") {
      const id = `job-${++next}`;
      data = {
        job_id: id,
        job_token: `token-${id}`,
        upload_path: `source-${id}`,
        upload_capability: "grant",
        status: "awaiting_upload",
      };
    } else if (call.method === "DELETE")
      data = state(path.split("/").at(-1), "cancelled", true);
    else if (path.endsWith("/start"))
      data = state(path.split("/").at(-2), "processing");
    else data = state(path.split("/").at(-1), "completed", true);
    return { ok: true, status: 200, json: async () => data };
  };
  w.eval(bundle.outputFiles[0].text);
  await until(() => !w.document.getElementById("workspace").hidden);
  const $ = (id) => w.document.getElementById(id);
  $("rights").checked = true;
  function select(name) {
    const bytes = new TextEncoder().encode(name);
    const file = {
      name: `${name}.mp4`,
      size: bytes.byteLength,
      arrayBuffer: async () => { throw new Error("Whole source allocation is forbidden"); },
      slice: (start, end) => ({ arrayBuffer: async () => bytes.slice(start, end).buffer }),
    };
    Object.defineProperty($("video-file"), "files", {
      configurable: true,
      value: [file],
    });
    $("video-file").dispatchEvent(new w.Event("change"));
  }
  function submit() {
    $("analysis-form").dispatchEvent(
      new w.Event("submit", { bubbles: true, cancelable: true }),
    );
  }
  return { w, $, calls, uploads, select, submit };
}

test("cancelled upload and stale poll cannot start or render a newer job", async (t) => {
  const oldPoll = deferred();
  let holdOldPoll = true;
  const h = await harness(t, {
    fetch: (call) => {
      if (
        call.path === "/api/hosted/jobs/job-1" &&
        call.method === "GET" &&
        holdOldPoll
      )
        return oldPoll.promise;
    },
  });
  h.select("first");
  h.submit();
  await until(() => h.uploads.length === 1);
  h.$("resume").click();
  await until(() =>
    h.calls.some((c) => c.path.endsWith("job-1") && c.method === "GET"),
  );
  h.$("cancel").click();
  await until(() => h.$("start").disabled === false);
  assert.equal(h.uploads[0].options.abortSignal.aborted, true);
  h.select("second");
  h.submit();
  await until(() => h.uploads.length === 2);
  // Simulate an upload implementation whose completion races with abort.
  h.uploads[0].resolve({});
  holdOldPoll = false;
  oldPoll.resolve(state("job-1", "failed", true));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(h.calls.filter((c) => c.path.endsWith("/start")).length, 0);
  assert.equal(h.$("run-status").textContent, "uploading");
  assert.equal(h.$("start").disabled, true);
  assert.equal(h.uploads[1].options.abortSignal.aborted, false);
  h.uploads[1].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
  const starts = h.calls.filter((c) => c.path.endsWith("/start"));
  assert.deepEqual(
    starts.map((c) => c.path),
    ["/api/hosted/jobs/job-2/start"],
  );
  assert.equal(starts[0].headers["X-Argon-Job-Token"], "token-job-2");
  const deleted = h.calls.find((c) => c.method === "DELETE");
  assert.equal(deleted.headers["X-Argon-Job-Token"], "token-job-1");
});

test("uncertain reservation retries reuse the same request ID and source hash", async (t) => {
  let first = true;
  const h = await harness(t, {
    fetch: (call) => {
      if (call.path === "/api/hosted/jobs" && first) {
        first = false;
        throw new Error("Connection lost");
      }
    },
  });
  h.select("same");
  h.submit();
  await until(() => h.$("notice").textContent.includes("Connection lost"));
  assert.equal(h.$("start").disabled, false);
  h.submit();
  await until(() => h.uploads.length === 1);
  const reservations = h.calls.filter((c) => c.path === "/api/hosted/jobs");
  assert.equal(reservations.length, 2);
  assert.equal(
    reservations[0].body.request_id,
    reservations[1].body.request_id,
  );
  assert.match(reservations[1].body.source_sha256, /^[a-f0-9]{64}$/);
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
});

test("parallel upload submits focus and shows only actual task progress and media deletion", async (t) => {
  let deleted = false;
  const payload = () => ({
    ...state("job-1", "completed", true),
    workflow: "parallel_inspection",
    media_retained: !deleted,
    tasks: [
      {
        id: "whole",
        kind: "whole_video",
        status: "completed",
        result: { summary: "A saved summary." },
        format_repairs: [
          {
            path: "events[0].category",
            raw_value: " assessment",
            normalized_value: "assessment",
            rule: "enum_whitespace",
          },
        ],
      },
      {
        id: "clip-1",
        kind: "clip",
        status: "completed",
        source_start_seconds: 0,
        source_end_seconds: 10,
        result: { observations: [], keyframes: [] },
      },
      {
        id: "frames-1",
        kind: "frames",
        clip_id: "clip-1",
        status: "failed",
        error: { class: "ValidationError" },
      },
    ],
    artifacts: [],
    progress: { completed_tasks: 3, total_tasks: 3, active_tasks: 0 },
    usage: {
      reported_total_tokens: 120,
      generation_attempts: 3,
      usage_complete: false,
    },
  });
  const h = await harness(t, {
    config: { workflows: ["one_pass", "parallel_inspection"] },
    fetch: (call) => {
      if (call.path === "/api/hosted/jobs/job-1" && call.method === "DELETE") {
        deleted = true;
        return payload();
      }
      if (
        call.path === "/api/hosted/jobs/job-1" ||
        call.path.endsWith("/start")
      )
        return payload();
    },
  });
  assert.equal(h.$("run-panel").hidden, true);
  assert.equal(h.$("question").hidden, false);
  assert.equal(h.$("media-kind"), null);
  h.$("question").value = "Look at the instruments.";
  h.select("parallel");
  h.submit();
  await until(() => h.uploads.length === 1);
  const reservation = h.calls.find((call) => call.path === "/api/hosted/jobs");
  assert.equal(reservation.body.workflow, "parallel_inspection");
  assert.equal(reservation.body.question, "Look at the instruments.");
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
  assert.deepEqual(
    [...h.$("workflow-steps").querySelectorAll("small")].map(
      (row) => row.textContent,
    ),
    ["Completed", "Completed", "Needs attention"],
  );
  assert.equal(
    h.$("task-progress").textContent,
    "3 of 3 tasks finished · 0 active",
  );
  assert.equal(h.$("cancel").textContent, "Delete saved media");
  assert.match(h.$("cleanup-note").textContent, /up to 8 hours/);
  assert.match(h.$("cleanup-note").textContent, /operator/);
  assert.equal(
    h.$("run-details").querySelector("summary").textContent,
    "Details · 1 format correction",
  );
  assert.match(h.$("trace-data").textContent, /"raw_value": " assessment"/);
  assert.equal(h.$("parallel-panel").hidden, false);
  assert.match(h.$("live-inspection").textContent, /Incomplete/);
  h.$("cancel").click();
  await until(() => h.$("cancel").hidden);
  assert.equal(h.$("run-status").textContent, "completed");
});

test("completed workflow without proposed frames ends explicitly instead of waiting", async (t) => {
  const payload = {
    ...state("job-1", "completed", true),
    workflow: "parallel_inspection",
    media_retained: true,
    tasks: [
      {
        id: "whole",
        kind: "whole_video",
        status: "completed",
        result: { summary: "Saved summary." },
      },
      {
        id: "clip-1",
        kind: "clip",
        status: "completed",
        source_start_seconds: 0,
        source_end_seconds: 10,
        result: { observations: [], keyframes: [] },
      },
    ],
    artifacts: [],
    progress: { completed_tasks: 2, total_tasks: 2, active_tasks: 0 },
    usage: {
      reported_total_tokens: 10,
      generation_attempts: 2,
      usage_complete: true,
    },
  };
  const h = await harness(t, {
    config: { workflows: ["parallel_inspection"] },
    fetch: (call) => {
      if (
        call.path === "/api/hosted/jobs/job-1" ||
        call.path.endsWith("/start")
      )
        return payload;
    },
  });
  h.select("no-frames");
  h.submit();
  await until(() => h.uploads.length === 1);
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
  assert.deepEqual(
    [...h.$("workflow-steps").querySelectorAll("small")].map(
      (row) => row.textContent,
    ),
    ["Completed", "Completed", "No frames selected"],
  );
  assert.equal(
    h
      .$("workflow-steps")
      .querySelector('[data-step="images"]')
      .getAttribute("aria-current"),
    "false",
  );
});

test("worker queue stays visible and polls cancellation until worker confirms", async (t) => {
  let cancelling = false;
  const h = await harness(t, {
    config: { workflows: ["parallel_inspection"], max_upload_bytes: 2 * 1024 ** 3 },
    fetch: (call) => {
      if (call.path.endsWith("/start") || call.path === "/api/hosted/jobs/job-1") {
        if (call.method === "DELETE") cancelling = true;
        return { ...state("job-1", cancelling ? "cancelling" : "queued_worker"),
          execution: "external_worker", workflow: "parallel_inspection", tasks: [], artifacts: [] };
      }
    },
  });
  h.select("full-source");
  h.submit();
  await until(() => h.uploads.length === 1);
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "queued worker");
  assert.match(h.$("stage-description").textContent, /Waiting for the media worker/);
  assert.match(h.$("cleanup-note").textContent, /media worker/);
  assert.equal(h.$("start").disabled, true);
  const reads = () => h.calls.filter(c => c.path === "/api/hosted/jobs/job-1" && c.method === "GET").length;
  const before = reads();
  h.$("cancel").click();
  await until(() => reads() > before);
  assert.equal(h.$("run-status").textContent, "cancelling");
  assert.equal(h.$("start").disabled, true);
});

test("a new tab recovers the same active job and retries its exact original upload", async (t) => {
  let started = false;
  const source = "original";
  const h = await harness(t, {
    activeJob: { job_id: "resumed", job_token: "saved-capability" },
    fetch: (call) => {
      if (call.path.endsWith("/upload-grant")) return {
        upload_path: "same-reserved-source", upload_capability: "new-upload-capability",
        size_bytes: source.length, source_sha256: createHash("sha256").update(source).digest("hex"),
      };
      if (call.path.endsWith("/start")) started = true;
      if (call.path.startsWith("/api/hosted/jobs/resumed"))
        return state("resumed", started ? "completed" : "awaiting_upload", started);
    },
  });
  await until(() => !h.$("finish-upload").hidden);
  h.select("wrong");
  h.$("finish-upload").click();
  await until(() => h.$("notice").textContent.includes("not the original"));
  assert.equal(h.uploads.length, 0);
  h.select(source);
  h.$("finish-upload").click();
  await until(() => h.uploads.length === 1);
  assert.equal(h.uploads[0].path, "same-reserved-source");
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
  assert.equal(h.calls.filter(c => c.path === "/api/hosted/jobs").length, 0);
  assert.equal(h.calls.filter(c => c.path.endsWith("/start")).length, 1);
});

test("verified local source starts the same workflow without a Vercel upload", async (t) => {
  const h = await harness(t, {
    config: { source_transport: "verified_local", workflows: ["parallel_inspection"] },
  });
  h.select("local-original");
  h.submit();
  await until(() => h.$("run-status").textContent === "completed");
  assert.equal(h.uploads.length, 0);
  assert.equal(h.calls.filter(c => c.path.endsWith("/start")).length, 1);
  assert.match(h.$("transfer-note").textContent, /does not upload to Vercel/);
  assert.match(h.$("transfer-note").textContent, /Model processing is not local/);
});

test("a completed first pass still shows preparation while its next tasks are being created", async (t) => {
  const payload = {
    ...state("job-1", "preparing_next_stage", false),
    workflow: "parallel_inspection",
    stage: "preparing_next_stage",
    media_retained: true,
    tasks: [
      {
        id: "whole",
        kind: "whole_video",
        status: "completed",
        result: { summary: "First pass complete." },
      },
    ],
    artifacts: [],
    progress: { completed_tasks: 1, total_tasks: 1, active_tasks: 0 },
    usage: {
      reported_total_tokens: 10,
      generation_attempts: 1,
      usage_complete: true,
    },
  };
  const h = await harness(t, {
    config: { workflows: ["parallel_inspection"] },
    fetch: (call) => {
      if (
        call.path === "/api/hosted/jobs/job-1" ||
        call.path.endsWith("/start")
      )
        return payload;
    },
  });
  h.select("next-stage");
  h.submit();
  await until(() => h.uploads.length === 1);
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "preparing next stage");
  assert.equal(
    h.$("stage-description").textContent,
    "Preparing the next stage.",
  );
  assert.doesNotMatch(h.$("stage-description").textContent, /ended/);
  assert.equal(h.$("start").disabled, true);
  assert.equal(
    h.$("workflow-steps").querySelector('[data-step="clips"] small')
      .textContent,
    "Waiting",
  );
});

test("a reserved local job resumes with the prepared original and no cloud grant", async (t) => {
  const source = "local-original";
  let started = false;
  const h = await harness(t, {
    activeJob: { job_id: "local-reserved", job_token: "same-owner-token" },
    config: { source_transport: "verified_local", workflows: ["parallel_inspection"],
      local_source: { filename: `${source}.mp4`, size_bytes: source.length,
        sha256: createHash("sha256").update(source).digest("hex") } },
    fetch: (call) => {
      if (call.path.endsWith("/upload-grant")) throw new Error("Local sources must not request cloud grants");
      if (call.path.endsWith("/start")) started = true;
      if (call.path.startsWith("/api/hosted/jobs/local-reserved"))
        return state("local-reserved", started ? "completed" : "awaiting_upload", started);
    },
  });
  await until(() => !h.$("finish-upload").hidden);
  h.select("wrong");
  h.$("finish-upload").click();
  await until(() => h.$("notice").textContent.includes("not the original"));
  assert.equal(h.calls.filter(c => c.path.endsWith("/start")).length, 0);
  assert.equal(h.$("finish-upload").disabled, false);
  h.select(source);
  h.$("finish-upload").click();
  await until(() => h.$("run-status").textContent === "completed");
  assert.equal(h.uploads.length, 0);
  assert.equal(h.calls.filter(c => c.path.endsWith("/upload-grant")).length, 0);
  assert.equal(h.calls.filter(c => c.path === "/api/hosted/jobs").length, 0);
  const starts = h.calls.filter(c => c.path.endsWith("/start"));
  assert.equal(starts.length, 1);
  assert.equal(starts[0].headers["X-Argon-Job-Token"], "same-owner-token");
});

test("repeated resume clicks share one pending grant and upload, then unlock after failure", async (t) => {
  const source = "original";
  const grant = deferred();
  let fail = true, started = false;
  const h = await harness(t, {
    activeJob: { job_id: "resume-once", job_token: "saved-token" },
    fetch: async (call) => {
      if (call.path.endsWith("/upload-grant")) {
        if (fail) return grant.promise;
        return { size_bytes: source.length, source_sha256: createHash("sha256").update(source).digest("hex"),
          upload_path: "unchanged-reserved-path", upload_capability: "new-grant" };
      }
      if (call.path.endsWith("/start")) started = true;
      if (call.path.startsWith("/api/hosted/jobs/resume-once"))
        return state("resume-once", started ? "completed" : "awaiting_upload", started);
    },
  });
  await until(() => !h.$("finish-upload").hidden);
  h.select(source);
  h.$("finish-upload").click();
  await until(() => h.calls.some(c => c.path.endsWith("/upload-grant")));
  assert.equal(h.$("finish-upload").disabled, true);
  // Dispatch directly as well as clicking, to exercise the handler's in-flight
  // guard independently of the native disabled-button behavior.
  h.$("finish-upload").dispatchEvent(new h.w.Event("click"));
  h.$("finish-upload").click();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.calls.filter(c => c.path.endsWith("/upload-grant")).length, 1);
  grant.reject(new Error("Grant connection interrupted"));
  await until(() => h.$("notice").textContent.includes("Grant connection interrupted"));
  assert.equal(h.$("finish-upload").disabled, false);
  fail = false;
  h.$("finish-upload").click();
  await until(() => h.uploads.length === 1);
  h.$("finish-upload").dispatchEvent(new h.w.Event("click"));
  assert.equal(h.calls.filter(c => c.path.endsWith("/upload-grant")).length, 2);
  h.uploads[0].resolve({});
  await until(() => h.$("run-status").textContent === "completed");
  assert.equal(h.uploads.length, 1);
  assert.equal(h.calls.filter(c => c.path.endsWith("/start")).length, 1);
});
