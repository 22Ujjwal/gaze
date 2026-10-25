import { cleanupLabel, counter, formatBytes, formatDuration, isTerminal, resultWarnings, savedInput, timestampParts } from './state.mjs';

const $ = id => document.getElementById(id);
const storageKey = 'argon-hospital-local-job-v1';
const pendingKey = 'argon-hospital-local-submission-v1';
const stageCopy = {
  queued: ['Queued', 'The server has accepted the job and is waiting for a worker.'],
  validating: ['Validating video', 'Checking the uploaded source and its duration.'],
  uploading: ['Uploading to Gemini', 'Sending the source file through the Gemini Files API.'],
  processing: ['Gemini is processing the file', 'Waiting for the uploaded video to become available for analysis.'],
  counting: ['Checking input tokens', 'Requesting a token estimate before generation.'],
  generating: ['Argon is analyzing the video', 'Waiting for a real model response. No percentage estimate is available.'],
  cleanup: ['Cleaning up the uploaded file', 'Requesting provider-side deletion and saving the outcome.'],
  complete: ['Analysis completed', 'The answer and provider usage are ready below.'],
  failed: ['Run failed', 'The error below is from this job. No successful result is implied.'],
  interrupted: ['Run interrupted', 'The job did not finish. Starting a new run is a separate submission.'],
};

let config;
let selectedFile;
let selectedDuration;
let previewUrl;
let downloadUrl;
let currentJob;
let pollTimer;
let pollVersion = 0;
let busy = false;
let savedContextUnknown = false;

function readSaved(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch { return null; }
}
function save(key, value) {
  try { value ? localStorage.setItem(key, JSON.stringify(value)) : localStorage.removeItem(key); } catch { /* Server persistence still works without browser storage. */ }
}
function showError(message) {
  $('error-notice').textContent = message;
  $('error-notice').hidden = !message;
}
function setBusy(value) {
  busy = value;
  ['video-file', 'question', 'media-kind', 'change-video'].forEach(id => { $(id).disabled = value || Boolean(currentJob); });
  $('submit-button').disabled = value || Boolean(currentJob) || !config || !selectedFile;
  $('submit-button').firstChild.textContent = currentJob ? (value ? 'Analysis in progress ' : 'Saved run ') : (value ? 'Submitting video ' : 'Analyze video ');
}
function time(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Not reported' : date.toLocaleString([], { dateStyle: 'short', timeStyle: 'medium' });
}
async function api(url, options) {
  const response = await fetch(url, { credentials: 'same-origin', ...options });
  let data;
  try { data = await response.json(); } catch { throw new Error(`The server returned an unreadable response (${response.status}).`); }
  if (!response.ok) throw new Error(data.error?.message || data.message || `The request failed (${response.status}).`);
  return data;
}
function releasePreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = undefined;
}
function updateSourceMetadata() {
  if (selectedFile) $('file-meta').textContent = `${formatBytes(selectedFile.size)} · ${formatDuration(selectedDuration)}`;
}
function chooseFile(file) {
  if (busy || !file) return;
  showError('');
  if (config && file.size > config.max_file_bytes) {
    showError(`This file exceeds the ${formatBytes(config.max_file_bytes)} upload limit.`);
    selectedFile = undefined;
    $('submit-button').disabled = true;
    return;
  }
  selectedFile = file;
  selectedDuration = undefined;
  releasePreview();
  previewUrl = URL.createObjectURL(file);
  $('source-video').src = previewUrl;
  $('file-name').textContent = file.name;
  $('file-meta').textContent = `${formatBytes(file.size)} · reading duration…`;
  $('source-caption').textContent = 'Local preview. Nothing has been sent to Gemini yet.';
  $('source-preview').hidden = false;
  $('upload-box').hidden = true;
  setBusy(false);
}
$('source-video').addEventListener('loadedmetadata', () => {
  if (!selectedFile || currentJob) return;
  selectedDuration = $('source-video').duration;
  updateSourceMetadata();
  if (config && Number.isFinite(selectedDuration) && selectedDuration > config.max_duration_seconds) {
    showError(`This video is ${formatDuration(selectedDuration)}. The current limit is ${formatDuration(config.max_duration_seconds)}.`);
    $('submit-button').disabled = true;
  }
});
$('source-video').addEventListener('error', () => {
  if (!selectedFile || currentJob) return;
  $('file-meta').textContent = `${formatBytes(selectedFile.size)} · browser preview unavailable`;
  $('source-caption').textContent = 'This browser could not preview the file. The server will still validate its format and duration before any Gemini call.';
});
$('video-file').addEventListener('change', event => chooseFile(event.target.files?.[0]));
$('change-video').addEventListener('click', () => $('video-file').click());
const uploadBox = $('upload-box');
uploadBox.addEventListener('dragover', event => { event.preventDefault(); if (!busy) uploadBox.classList.add('dragging'); });
uploadBox.addEventListener('dragleave', () => uploadBox.classList.remove('dragging'));
uploadBox.addEventListener('drop', event => {
  event.preventDefault();
  uploadBox.classList.remove('dragging');
  chooseFile(event.dataTransfer?.files?.[0]);
});
$('question').addEventListener('input', () => { $('question-length').textContent = `${$('question').value.length.toLocaleString()} / 2,000`; });

$('analysis-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy || !selectedFile || !config) return;
  if (selectedFile.size > config.max_file_bytes || (Number.isFinite(selectedDuration) && selectedDuration > config.max_duration_seconds)) {
    showError('Choose a video within the displayed size and duration limits.');
    return;
  }
  const question = $('question').value.trim();
  const mediaKind = $('media-kind').value;
  const signature = JSON.stringify([selectedFile.name, selectedFile.size, selectedFile.lastModified, question, mediaKind]);
  const pending = readSaved(pendingKey);
  // A retry after an uncertain network response must reuse the submission key.
  const requestId = pending?.signature === signature ? pending.request_id : crypto.randomUUID();
  save(pendingKey, { signature, request_id: requestId });
  const form = new FormData();
  form.append('file', selectedFile);
  form.append('question', question);
  form.append('media_kind', mediaKind);
  form.append('request_id', requestId);
  setBusy(true);
  showError('');
  $('submit-note').textContent = 'Uploading to the local server…';
  let accepted = false;
  try {
    const job = await api('/api/jobs', { method: 'POST', body: form });
    accepted = true;
    currentJob = job.job_id;
    save(storageKey, { job_id: job.job_id });
    save(pendingKey, null);
    $('submit-note').textContent = 'Job accepted. Status updates come from the server.';
    await openJob(job.job_id, false);
  } catch (error) {
    if (accepted) {
      showError(`The job was accepted, but its status could not be loaded: ${error.message} Reload this page to restore it without resubmitting.`);
      $('submit-note').textContent = 'Accepted job saved. Reload to reconnect.';
      return;
    }
    showError(`${error.message} You can retry this same submission; its request ID will be reused.`);
    $('submit-note').textContent = 'Submission not confirmed. No new request ID will be created on an unchanged retry.';
    setBusy(false);
  }
});

function renderStatus(job) {
  currentJob = job.job_id;
  save(storageKey, { job_id: job.job_id });
  $('job-empty').hidden = true;
  $('job-active').hidden = false;
  $('job-id').textContent = job.job_id;
  $('job-badge').textContent = job.status || 'Unknown';
  $('job-badge').className = `status-badge ${job.status === 'completed' ? 'success' : isTerminal(job.status) ? 'warning' : 'active'}`;
  const phase = job.stage || job.status;
  const labels = stageCopy[phase] || [phase || 'Not reported', 'Displaying the latest server-reported phase.'];
  $('stage-label').textContent = labels[0];
  $('stage-description').textContent = labels[1];
  $('job-created').textContent = time(job.created_at);
  $('job-started').textContent = time(job.started_at);
  $('job-finished').textContent = time(job.finished_at);
  $('new-run').hidden = !isTerminal(job.status);
  if (job.error) showError(job.error.message || 'The server reported a job error.');
  $('poll-message').textContent = isTerminal(job.status)
    ? 'Saved on the local server. Opening this job does not run the model again.'
    : 'You can reload this page; the job continues on the server.';
  $('submit-note').textContent = isTerminal(job.status)
    ? 'Viewing a saved run. Use Start another analysis for a new submission.'
    : 'This job is already submitted. Status updates do not start new model calls.';
  setBusy(!isTerminal(job.status));
  if (isTerminal(job.status)) $('submit-button').disabled = true;
}

async function openJob(jobId, restoreMedia = true) {
  if (!/^[A-Za-z0-9_-]{1,128}$/.test(jobId || '')) throw new Error('Enter a valid job ID.');
  clearTimeout(pollTimer);
  const version = ++pollVersion;
  showError('');
  $('result-panel').hidden = true;
  const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
  if (version !== pollVersion) return;
  renderStatus(job);
  if (restoreMedia) {
    savedContextUnknown = true;
    $('input-fields').hidden = true;
    $('saved-context-note').hidden = false;
    $('saved-context-note').textContent = 'The original question and footage type will load from this job’s saved result. They are not yet available here.';
    selectedFile = undefined;
    selectedDuration = undefined;
    releasePreview();
    $('source-video').src = `/api/jobs/${encodeURIComponent(jobId)}/media`;
    $('source-preview').hidden = false;
    $('upload-box').hidden = true;
    $('file-name').textContent = 'Saved source video';
    $('file-meta').textContent = `Job ${jobId}`;
  }
  $('change-video').disabled = true;
  $('source-caption').textContent = 'Source file for this saved job. Timestamps in the answer refer to this video.';
  const poll = async () => {
    if (version !== pollVersion) return;
    try {
      const state = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
      if (version !== pollVersion) return;
      renderStatus(state);
      if (state.has_result || isTerminal(state.status)) await loadResult(jobId, version);
      if (!isTerminal(state.status)) pollTimer = setTimeout(poll, 2500);
    } catch (error) {
      if (version !== pollVersion) return;
      $('poll-message').textContent = `Status unavailable: ${error.message} Retrying the status check in 5 seconds; no new analysis is submitted.`;
      pollTimer = setTimeout(poll, 5000);
    }
  };
  if (job.has_result || isTerminal(job.status)) await loadResult(jobId, version);
  if (!isTerminal(job.status)) pollTimer = setTimeout(poll, 1500);
}

async function loadResult(jobId, version) {
  const payload = await api(`/api/jobs/${encodeURIComponent(jobId)}/result`);
  if (version !== pollVersion || (!payload.result && !isTerminal(payload.status))) return;
  const result = payload.result || {};
  const inputs = savedInput(result);
  if (inputs) {
    $('media-kind').value = inputs.media_kind;
    $('question').value = inputs.question;
    $('question-length').textContent = `${inputs.question.length.toLocaleString()} / 2,000`;
    $('input-fields').hidden = false;
    $('saved-context-note').hidden = false;
    $('saved-context-note').textContent = inputs.question
      ? 'Original footage type and question, restored from this saved run.'
      : 'Original footage type restored. No optional question was supplied for this run.';
    savedContextUnknown = false;
  } else if (savedContextUnknown && isTerminal(payload.status)) {
    $('saved-context-note').textContent = 'The original question and footage type are unavailable in this saved result. No defaults are being substituted.';
  }
  const usage = result.usage_metadata || {};
  const settings = result.settings || {};
  $('usage-input').textContent = counter(usage.prompt_token_count);
  $('usage-output').textContent = counter(usage.candidates_token_count);
  $('usage-total').textContent = counter(usage.total_token_count);
  $('served-model').textContent = result.model_served || 'Not reported';
  $('video-mode').textContent = settings.processing || 'Not reported';
  $('video-fps').textContent = typeof settings.fps === 'number' ? `${settings.fps} fps` : 'Not reported';
  $('video-resolution').textContent = settings.media_resolution || 'Not reported';
  $('thinking-level').textContent = settings.thinking_level || 'Not reported';
  $('finish-reason').textContent = result.finish_reasons?.join(', ') || 'Not reported';
  $('cleanup-status').textContent = cleanupLabel(result.file_cleanup);
  $('cost-status').textContent = typeof result.cost_usd === 'number' ? `$${result.cost_usd.toFixed(4)} (reported)` : 'Not verified';
  const warnings = resultWarnings(payload);
  $('result-warning').textContent = warnings.join(' ');
  $('result-warning').hidden = warnings.length === 0;
  const answer = typeof payload.analysis === 'string' && payload.analysis.trim() ? payload.analysis : 'No analysis text was returned. Inspect the saved JSON for the run outcome.';
  const duration = result.source?.duration_seconds;
  const fragment = document.createDocumentFragment();
  for (const part of timestampParts(answer, duration)) {
    if (typeof part.seconds !== 'number') fragment.append(document.createTextNode(part.text));
    else {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'timestamp';
      button.textContent = part.text;
      button.setAttribute('aria-label', `Seek source video to ${part.text}`);
      button.addEventListener('click', () => {
        $('source-video').currentTime = part.seconds;
        $('source-video').scrollIntoView({ block: 'center', behavior: 'smooth' });
        $('source-video').play().catch(() => { /* Browser may require another play gesture. */ });
      });
      fragment.append(button);
    }
  }
  $('analysis-answer').replaceChildren(fragment);
  if (downloadUrl) URL.revokeObjectURL(downloadUrl);
  downloadUrl = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
  $('download-result').href = downloadUrl;
  $('download-result').download = `argon-${jobId}.json`;
  $('result-panel').hidden = false;
}

$('restore-button').addEventListener('click', () => {
  openJob($('restore-id').value.trim()).catch(error => showError(error.message));
});
$('restore-id').addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); $('restore-button').click(); }
});
$('new-run').addEventListener('click', () => {
  clearTimeout(pollTimer);
  pollVersion += 1;
  currentJob = undefined;
  savedContextUnknown = false;
  selectedFile = undefined;
  selectedDuration = undefined;
  save(storageKey, null);
  $('analysis-form').reset();
  $('input-fields').hidden = false;
  $('saved-context-note').hidden = true;
  $('question-length').textContent = '0 / 2,000';
  $('source-video').pause();
  $('source-video').removeAttribute('src');
  $('source-video').load();
  releasePreview();
  $('source-preview').hidden = true;
  $('upload-box').hidden = false;
  $('job-empty').hidden = false;
  $('job-active').hidden = true;
  $('result-panel').hidden = true;
  $('job-badge').textContent = 'Ready';
  $('job-badge').className = 'status-badge idle';
  $('submit-note').textContent = 'Each submission starts a real model run.';
  showError('');
  setBusy(false);
  $('video-file').focus();
});

async function initialize() {
  try {
    config = await api('/api/config');
    $('configured-model').textContent = config.model;
    $('file-limits').textContent = `${Math.round(config.max_file_bytes / 1024 / 1024)} MiB · up to ${config.max_duration_seconds / 60} minutes`;
    $('connection-notice').hidden = true;
    setBusy(false);
    const saved = readSaved(storageKey);
    if (saved?.job_id) {
      try { await openJob(saved.job_id); }
      catch (error) { showError(`Could not restore the saved job: ${error.message} You can open a different job or choose a new video.`); }
    }
  } catch (error) {
    $('connection-notice').textContent = `Local service unavailable: ${error.message} Start the server or reload to reconnect.`;
    $('connection-notice').classList.add('error');
  }
}
initialize();
