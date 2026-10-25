import { upload } from "@vercel/blob/client";
import { renderInspection } from "../cases/app.js";
import { inspectionFromHosted } from "./inspection.mjs";
import { hashSource } from "./source-hash.mjs";
import {
  renderAnalysis,
  formatDuration,
  formatBytes,
  counter,
} from "../../live/assets/state.mjs";

const $ = (id) => document.getElementById(id);
const terminal = new Set([
  "completed",
  "incomplete",
  "failed",
  "cancelled",
  "budget_exceeded",
]);
let config, current, result, timer, previewUrl, previewHash, previewReady;
let revision = 0,
  reservationInFlight = false,
  uploadResumeInFlight = false,
  activeUpload,
  inspectionSignature,
  inspectionView;
const storageKey = "argon-hosted-job";
try {
  current = JSON.parse(sessionStorage.getItem(storageKey));
} catch {
  /* Empty browser session. */
}

function notice(text = "") {
  $("notice").textContent = text;
}
function scope() {
  return current
    ? { job_id: current.job_id, job_token: current.job_token, revision }
    : null;
}
function isCurrent(job) {
  return (
    job &&
    job.revision === revision &&
    job.job_id === current?.job_id &&
    job.job_token === current?.job_token
  );
}
async function api(path, { method = "GET", body, job = null } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (job) headers["X-Argon-Job-Token"] = job.job_token;
  const response = await fetch(`/api/hosted${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response
    .json()
    .catch(() => ({ error: `Server returned ${response.status}.` }));
  if (!response.ok)
    throw new Error(
      typeof data.error === "string"
        ? data.error
        : `Request failed (${response.status}).`,
    );
  return data;
}
function renderProgress(data) {
  const parallel = data.workflow === "parallel_inspection";
  const tasks = Array.isArray(data.tasks) ? data.tasks : [];
  const groups = {
    video: ["whole_video", "video_index"],
    clips: ["clip", "video"],
    images: ["frames", "frame", "crop", "crops"],
  };
  for (const step of $("workflow-steps").children) {
    const key = step.dataset.step;
    const assigned = tasks.filter((task) => groups[key].includes(task.kind));
    let state = "Waiting";
    if (!parallel && key !== "video") state = "Not in this run";
    else if (assigned.length) {
      if (
        assigned.some((task) =>
          ["failed", "incomplete", "attention_required"].includes(task.status),
        )
      )
        state = "Needs attention";
      else if (assigned.every((task) => task.status === "completed"))
        state = "Completed";
      else if (
        assigned.some((task) =>
          ["running", "generating", "processing"].includes(task.status),
        )
      )
        state = "In progress";
    } else if (parallel && data.status === "completed" && key !== "video") {
      state = key === "images" ? "No frames selected" : "No clips selected";
    } else if (parallel && terminal.has(data.status)) {
      state = "Not run";
    } else if (!parallel && key === "video") {
      if (data.status === "completed") state = "Completed";
      else if (["generating", "processing", "submitting"].includes(data.stage))
        state = "In progress";
    }
    step.dataset.state = state.toLowerCase().replaceAll(" ", "-");
    step.querySelector("small").textContent = state;
    step.setAttribute(
      "aria-current",
      state === "In progress" ? "step" : "false",
    );
  }
  const progress = data.progress;
  $("task-progress").textContent =
    progress &&
    Number.isInteger(progress.completed_tasks) &&
    Number.isInteger(progress.total_tasks)
      ? `${progress.completed_tasks} of ${progress.total_tasks} tasks finished${Number.isInteger(progress.active_tasks) ? ` · ${progress.active_tasks} active` : ""}`
      : "";
}
function saveJob() {
  sessionStorage.setItem(
    storageKey,
    JSON.stringify({ job_id: current.job_id, job_token: current.job_token }),
  );
}
function fact(name, value) {
  const dt = document.createElement("dt");
  dt.textContent = name;
  const dd = document.createElement("dd");
  dd.textContent = value;
  $("run-facts").append(dt, dd);
}
function render(data, job) {
  if (!isCurrent(job) || data.job_id !== job.job_id) return false;
  result = data;
  $("run-panel").hidden = false;
  $("run-details").querySelector("summary").textContent = "Details";
  renderProgress(data);
  $("run-status").textContent = data.status.replaceAll("_", " ");
  const stages = {
    whole_video: "Reading the full recording.",
    clips: "Inspecting selected clips.",
    frames: "Checking source frames.",
    crops: "Inspecting selected crops.",
    awaiting_upload: "Waiting for the reserved source upload.",
    queued_worker: config.source_transport === "verified_local"
      ? "Original verified. Waiting for the media worker."
      : "Upload complete. Waiting for the media worker.",
    worker_starting: "Media worker connected. Sending the complete recording to Gemini.",
    cancelling: "Cancellation requested. Waiting for the media worker to finish cleanup.",
    transferring: "Copying the source to Gemini.",
    processing: "Gemini is preparing the video.",
    preparing_next_stage: "Preparing the next stage.",
    submitting: "Checking context and submitting once.",
    generating: "Argon is examining the recording.",
    attention_required:
      "The request outcome is uncertain. It will not be submitted again automatically.",
    finished: "The run has ended. Review its status and cleanup below.",
  };
  $("stage-description").textContent = stages[data.stage] || data.stage;
  $("run-facts").replaceChildren();
  fact("Model", data.result?.model_returned || config.model);
  if (data.execution === "external_worker")
    fact("Processing", "Local media worker · results appear here as each stage finishes");
  if (data.source) {
    fact("Source duration", formatDuration(data.source.duration_seconds));
    fact("Source size", formatBytes(data.source.size_bytes));
  }
  if (data.token_preflight)
    fact("Static token estimate", counter(data.token_preflight.input_tokens));
  if (data.result?.usage)
    fact("Reported tokens", counter(data.result.usage.total_tokens));
  if (data.result) {
    fact("Processing calls", counter(data.result.navigation_calls));
    fact("Dollar cost", "Not verified");
  }
  if (data.error)
    notice(
      `Run needs attention: ${data.error.class || "request failed"}. ${data.error.create_outcome_unknown ? "A model request may have started. Do not submit it again." : "Open Details for the saved result."}`,
    );
  const cleanup = data.cleanup || {};
  $("cleanup-note").textContent =
    data.released && data.media_retained
      ? "Analysis finished. Gallery access lasts up to 8 hours. Delete saved media before access expires; later recovery or deletion needs an operator."
      : data.recovery_required
        ? "Automatic recovery is stopped. An operator must inspect the saved job before another run."
        : data.released
          ? "Cleanup requested. Result records remain private; deletion is not independently verified."
          : terminal.has(data.status)
            ? "Cleanup is not complete. Keep polling or use “Cancel / retry cleanup”."
            : data.execution === "external_worker"
              ? "The media worker processes the recording. This page updates as clips and images are ready."
              : "Keep this tab available to follow the run and finish cleanup.";
  $("cancel").hidden = Boolean(data.released) && !data.media_retained;
  $("cancel").textContent =
    data.released && data.media_retained
      ? "Delete saved media"
      : "Cancel / finish cleanup";
  $("resume").hidden = false;
  $("finish-upload").hidden =
    data.stage !== "awaiting_upload" || activeUpload?.job.job_id === job.job_id;
  $("download").hidden = false;
  $("start").disabled = !data.released;
  if (data.workflow === "parallel_inspection") {
    renderParallel(data);
  } else if (data.result) {
    $("parallel-panel").hidden = true;
    $("trace").hidden = false;
    $("trace-data").textContent = JSON.stringify(
      { steps: data.result.steps, usage: data.result.usage, cleanup },
      null,
      2,
    );
    $("result-panel").hidden = !data.result.output_text;
    renderAnalysis($("answer"), data.result.output_text, {
      durationSeconds: data.source?.duration_seconds,
      onTimestamp: (seconds) => {
        if (!previewUrl || previewHash !== data.source?.sha256) {
          notice(
            "Choose the same local video to play this timestamp. The source hash must match the saved run.",
          );
          return;
        }
        $("source-video").currentTime = seconds;
        $("source-video")
          .play()
          .catch(() => {});
        $("preview-panel").scrollIntoView({
          behavior: "smooth",
          block: "center",
        });
      },
    });
  }
  return (
    !data.released &&
    !data.recovery_required &&
    data.stage !== "attention_required" &&
    data.stage !== "awaiting_upload"
  );
}
function renderParallel(data) {
  const signature = JSON.stringify({
    job: data.job_id,
    tasks: data.tasks,
    artifacts: data.artifacts,
    media_retained: data.media_retained,
  });
  const inspection = inspectionFromHosted(data);
  $("parallel-panel").hidden = !inspection?.clips.length;
  if (inspection?.clips.length && signature !== inspectionSignature) {
    const viewState = inspectionView?.getState();
    inspectionView = renderInspection($("live-inspection"), inspection, {
      viewState,
      onSeek: (seconds) => {
        if (!previewUrl || previewHash !== data.source?.sha256) {
          notice("Choose the same original video to inspect this source time.");
          return;
        }
        $("source-video").currentTime = seconds;
        $("source-video")
          .play()
          .catch(() => {});
        $("preview-panel").scrollIntoView({
          behavior: "smooth",
          block: "center",
        });
      },
    });
    inspectionSignature = signature;
  }
  const whole = data.tasks?.find((task) => task.kind === "whole_video");
  $("result-panel").hidden = !whole?.result?.summary;
  if (whole?.result?.summary) renderAnalysis($("answer"), whole.result.summary);
  $("trace").hidden = false;
  $("trace-data").textContent = JSON.stringify(
    {
      tasks: data.tasks,
      protocol: data.protocol,
      selection: data.selection,
      usage: data.usage,
      recovery: data.recovery,
      cleanup: data.cleanup,
    },
    null,
    2,
  );
  const formatRepairs = (data.tasks || []).reduce(
    (total, task) => total + (task.format_repairs?.length || 0),
    0,
  );
  $("run-details").querySelector("summary").textContent = formatRepairs
    ? `Details · ${formatRepairs} format correction${formatRepairs === 1 ? "" : "s"}`
    : "Details";
  if (formatRepairs)
    fact(
      "Format corrections",
      `${formatRepairs} · exact changes in Model steps & usage`,
    );
  if (data.usage) {
    fact(data.recovery ? "New tokens in this run" : "Reported tokens", counter(data.usage.reported_total_tokens));
    fact(data.recovery ? "New model requests" : "Model requests", counter(data.usage.generation_attempts));
    fact(
      "Usage complete",
      data.usage.usage_complete ? "Yes" : "Not fully reported",
    );
  }
  if (data.recovery) {
    fact("Reused first pass", `${counter(data.recovery.reused_usage?.total_tokens)} tokens from the preserved run; no repeat whole-video request`);
    fact("Original run", data.recovery.original_job_id);
  }
}
async function poll(job = scope()) {
  if (!isCurrent(job)) return;
  clearTimeout(timer);
  try {
    if (render(await api(`/jobs/${job.job_id}`, { job }), job))
      timer = setTimeout(() => poll(job), 5000);
  } catch (error) {
    if (isCurrent(job)) {
      notice(
        `${error.message} Your saved run has not been resubmitted. Use “Check saved run” to retry reading it.`,
      );
      $("resume").hidden = false;
    }
  }
}
async function preview(file) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewHash = null;
  previewUrl = URL.createObjectURL(file);
  const thisUrl = previewUrl;
  $("source-video").src = previewUrl;
  $("preview-panel").hidden = false;
  $("source-summary").textContent =
    `${file.name} · ${formatBytes(file.size)} · Playback stays in your browser.`;
  if (file.size <= (config?.max_upload_bytes || 104857600)) {
    const digest = await hashSource(file, {
      cancelled: () => previewUrl !== thisUrl,
      onProgress: (fraction) => {
        if (previewUrl === thisUrl)
          $("source-summary").textContent = `${file.name} · ${formatBytes(file.size)} · Checking source ${Math.round(fraction * 100)}%`;
      },
    });
    if (previewUrl === thisUrl) {
      previewHash = digest;
      $("source-summary").textContent = `${file.name} · ${formatBytes(file.size)} · Source checked · Playback stays in your browser.`;
    }
  }
}
async function initialize() {
  try {
    config = await api("/config");
    $("unlock").hidden = config.authenticated;
    $("workspace").hidden = !config.authenticated;
    $("limits").textContent =
      `Up to ${formatBytes(config.max_upload_bytes)} · ${formatDuration(config.max_duration_seconds)}`;
    const parallel = config.workflows?.includes("parallel_inspection");
    $("workflow-note").textContent = parallel
      ? "Follow the full recording into selected clips, source frames and close-up crops."
      : "Whole-video analysis is available. Saved recordings also include clip and frame inspection.";
    if (config.source_transport === "verified_local") {
      $("workflow-note").textContent = "Select the connected original recording. The local worker sends it directly to Gemini and saves the clips and images here.";
      $("rights-label").textContent = "I can process this footage with Gemini. No private patient data.";
      $("transfer-note").textContent = "This local demo uses the operator-verified original file. It does not upload to Vercel. The complete source goes to Gemini; progress, clips, frames and crops stay in the local run folder. The worker continues independently of this tab. Model processing is not local.";
    }
    if (config.authenticated) {
      const active = await api("/active-job");
      if (active.job_id) {
        current = active;
        saveJob();
      }
    }
    if (current && config.authenticated) {
      $("resume").hidden = false;
      $("cancel").hidden = false;
      await poll();
    }
  } catch (error) {
    notice(error.message);
    $("unlock-form").querySelector("button").disabled = true;
  }
}
$("unlock-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  notice();
  try {
    await api("/session", {
      method: "POST",
      body: { access_code: $("access-code").value },
    });
    $("access-code").value = "";
    await initialize();
  } catch (error) {
    notice(error.message);
  }
});

async function uploadSource(reserved, file, job) {
  const localSource = config.source_transport === "verified_local";
  const transfer = { job, controller: new AbortController() };
  activeUpload = transfer;
  $("finish-upload").hidden = true;
  $("upload-progress").hidden = Boolean(reserved.upload_complete) || localSource;
  $("upload-progress").value = 0;
  $("run-status").textContent = localSource ? "starting worker" : "uploading";
  $("stage-description").textContent = localSource
    ? "Using the complete verified recording on the local worker."
    : reserved.upload_complete
    ? "Upload found. Starting the saved run."
    : "Uploading the complete original to private storage.";
  $("cleanup-note").textContent = localSource
    ? "Local processing state and media stay in the run folder. Gemini processes the full source."
    : "Keep this tab open until the upload finishes. The worker can then run independently.";
  try {
    if (!reserved.upload_complete && !localSource) await upload(reserved.upload_path, file, {
      access: "private",
      handleUploadUrl: "/api/upload-token",
      clientPayload: reserved.upload_capability,
      multipart: true,
      abortSignal: transfer.controller.signal,
      onUploadProgress: (event) => {
        if (isCurrent(job)) $("upload-progress").value = event.percentage;
      },
    });
    if (!isCurrent(job)) return;
    $("upload-progress").hidden = true;
    render(await api(`/jobs/${job.job_id}/start`, { method: "POST", job }), job);
    await poll(job);
  } finally {
    if (activeUpload === transfer) activeUpload = null;
  }
}
$("video-file").addEventListener("change", () => {
  const file = $("video-file").files[0];
  if (file) previewReady = preview(file).catch((error) => notice(`Could not check source: ${error.message}`));
});
$("analysis-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  notice();
  const file = $("video-file").files[0];
  if (reservationInFlight || (current && !result?.released)) {
    notice("Finish or cancel the saved job before starting another.");
    return;
  }
  if (!file || file.size > config.max_upload_bytes) {
    notice("Choose a video within the upload limit.");
    return;
  }
  const attempt = ++revision;
  reservationInFlight = true;
  let job;
  $("start").disabled = true;
  clearTimeout(timer);
  $("result-panel").hidden = true;
  $("parallel-panel").hidden = true;
  inspectionSignature = null;
  inspectionView = null;
  $("trace").hidden = true;
  $("download").hidden = true;
  $("cleanup-note").textContent = "";
  $("run-facts").replaceChildren();
  $("run-status").textContent = "checking source";
  $("stage-description").textContent = "Checking the original recording before upload.";
  try {
    await previewReady;
    if (!previewHash || file !== $("video-file").files[0])
      throw new Error("The source changed while preparing. Select it again.");
    const input = {
      filename: file.name,
      size_bytes: file.size,
      source_sha256: previewHash,
      media_kind: "general",
      workflow: config.workflows?.includes("parallel_inspection")
        ? "parallel_inspection"
        : "one_pass",
      question: $("question").value.trim() || null,
      rights_confirmed: $("rights").checked,
    };
    const pending = JSON.parse(
      sessionStorage.getItem("argon-pending-reservation") || "null",
    );
    if (pending && JSON.stringify(pending.input) !== JSON.stringify(input))
      throw new Error(
        "An earlier reservation has an unknown outcome. Retry with the same source and question.",
      );
    const reservation = pending || { input, request_id: crypto.randomUUID() };
    sessionStorage.setItem(
      "argon-pending-reservation",
      JSON.stringify(reservation),
    );
    const reserved = await api("/jobs", {
      method: "POST",
      body: { ...input, request_id: reservation.request_id },
    });
    if (attempt !== revision) return;
    current = reserved;
    result = null;
    job = scope();
    reservationInFlight = false;
    sessionStorage.removeItem("argon-pending-reservation");
    saveJob();
    $("run-panel").hidden = false;
    renderProgress({
      workflow: input.workflow,
      stage: "awaiting_upload",
      tasks: [],
    });
    $("cancel").hidden = false;
    $("resume").hidden = false;
    $("run-status").textContent = "uploading";
    $("stage-description").textContent =
      "Uploading directly to private storage.";
    $("upload-progress").hidden = false;
    if (reserved.status !== "awaiting_upload") {
      $("upload-progress").hidden = true;
      await poll(job);
      return;
    }
    await uploadSource(reserved, file, job);
  } catch (error) {
    if (attempt !== revision) return;
    notice(
      `${error.message} ${job ? "Check or cancel the saved run before starting again." : "Retry the same input to recover its reservation."}`,
    );
    $("upload-progress").hidden = true;
    $("start").disabled = Boolean(current && !result?.released);
  } finally {
    if (attempt === revision) reservationInFlight = false;
  }
});
$("resume").addEventListener("click", () => poll());
$("finish-upload").addEventListener("click", async () => {
  const job = scope();
  if (!isCurrent(job) || uploadResumeInFlight || activeUpload?.job.job_id === job.job_id) return;
  uploadResumeInFlight = true;
  $("finish-upload").disabled = true;
  try {
    const file = $("video-file").files[0];
    if (!file) throw new Error("Choose the original recording above to resume this upload.");
    await previewReady;
    if (!isCurrent(job)) return;
    let grant;
    if (config.source_transport === "verified_local") {
      const source = config.local_source;
      if (!source) throw new Error("The local worker has no prepared recording. Check its configuration.");
      grant = { size_bytes: source.size_bytes, source_sha256: source.sha256, upload_complete: true };
    } else {
      grant = await api(`/jobs/${job.job_id}/upload-grant`, { method: "POST", job });
    }
    if (!isCurrent(job)) return;
    if (file !== $("video-file").files[0] || file.size !== grant.size_bytes || previewHash !== grant.source_sha256)
      throw new Error("This is not the original recording. Its size and SHA-256 must match the saved run.");
    notice();
    await uploadSource(grant, file, job);
  } catch (error) {
    if (isCurrent(job)) {
      notice(error.message);
      $("upload-progress").hidden = true;
      $("finish-upload").hidden = false;
    }
  } finally {
    uploadResumeInFlight = false;
    $("finish-upload").disabled = false;
  }
});
$("cancel").addEventListener("click", async () => {
  if (!current || reservationInFlight) return;
  ++revision;
  const job = scope();
  clearTimeout(timer);
  if (activeUpload?.job.job_id === job.job_id) activeUpload.controller.abort();
  $("start").disabled = true;
  $("upload-progress").hidden = true;
  try {
    render(await api(`/jobs/${job.job_id}`, { method: "DELETE", job }), job);
    if (result?.execution === "external_worker" && !result?.released) await poll(job);
  } catch (error) {
    if (isCurrent(job)) notice(error.message);
  }
});
$("download").addEventListener("click", () => {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = `argon-${current.job_id}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
initialize();
