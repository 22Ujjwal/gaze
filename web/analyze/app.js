import { upload } from '@vercel/blob/client';
import { renderAnalysis, formatDuration, formatBytes, counter } from '../../live/assets/state.mjs';

const $ = id => document.getElementById(id);
const terminal = new Set(['completed', 'incomplete', 'failed', 'cancelled', 'budget_exceeded']);
let config, current, result, timer, previewUrl, previewHash, previewReady;
let revision = 0, reservationInFlight = false, activeUpload;
const storageKey = 'argon-hosted-job';
try { current = JSON.parse(sessionStorage.getItem(storageKey)); } catch { /* Empty browser session. */ }

function notice(text = '') { $('notice').textContent = text; }
function scope() { return current ? { job_id: current.job_id, job_token: current.job_token, revision } : null; }
function isCurrent(job) { return job && job.revision === revision && job.job_id === current?.job_id && job.job_token === current?.job_token; }
async function api(path, { method = 'GET', body, job = null } = {}) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (job) headers['X-Argon-Job-Token'] = job.job_token;
  const response = await fetch(`/api/hosted${path}`, { method, headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined });
  const data = await response.json().catch(() => ({ error: `Server returned ${response.status}.` }));
  if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : `Request failed (${response.status}).`);
  return data;
}
function saveJob() { sessionStorage.setItem(storageKey, JSON.stringify({ job_id: current.job_id, job_token: current.job_token })); }
function fact(name, value) { const dt = document.createElement('dt'); dt.textContent = name; const dd = document.createElement('dd'); dd.textContent = value; $('run-facts').append(dt, dd); }
function render(data, job) {
  if (!isCurrent(job) || data.job_id !== job.job_id) return false;
  result = data;
  $('run-status').textContent = data.status.replaceAll('_', ' ');
  const stages = { awaiting_upload: 'Waiting for the reserved source upload.', transferring: 'Copying the source to Gemini.', processing: 'Gemini is preparing the video.', submitting: 'Checking context and submitting once.', generating: 'Argon is examining the recording.', attention_required: 'The request outcome is uncertain. It will not be submitted again automatically.', finished: 'The run has ended. Review its status and cleanup below.' };
  $('stage-description').textContent = stages[data.stage] || data.stage;
  $('run-facts').replaceChildren();
  fact('Model', data.result?.model_returned || config.model);
  if (data.source) { fact('Source duration', formatDuration(data.source.duration_seconds)); fact('Source size', formatBytes(data.source.size_bytes)); }
  if (data.token_preflight) fact('Static token estimate', counter(data.token_preflight.input_tokens));
  if (data.result?.usage) fact('Reported tokens', counter(data.result.usage.total_tokens));
  if (data.result) { fact('Processing calls', counter(data.result.navigation_calls)); fact('Dollar cost', 'Not verified'); }
  if (data.error) notice(`Run needs attention: ${data.error.class || 'request failed'}. ${data.error.create_outcome_unknown ? 'A model request may have started. Do not submit it again.' : 'Inspect the downloaded result for details.'}`);
  const cleanup = data.cleanup || {};
  $('cleanup-note').textContent = data.recovery_required ? 'Automatic recovery is stopped. An operator must inspect the saved job before another run.' : data.released ? 'File, stored interaction and temporary Blob cleanup requests accepted. Deletion was not independently verified. Result records remain private in this project.' : terminal.has(data.status) ? 'Cleanup is not complete. Keep polling or use “Cancel / retry cleanup”.' : 'Closing this page does not cancel processing or finish cleanup. Return in this browser tab to check the saved run.';
  $('cancel').hidden = Boolean(data.released);
  $('resume').hidden = false;
  $('finish-upload').hidden = data.stage !== 'awaiting_upload' || activeUpload?.job.job_id === job.job_id;
  $('download').hidden = false;
  $('start').disabled = !data.released;
  if (data.result) {
    $('trace').hidden = false;
    $('trace-data').textContent = JSON.stringify({ steps: data.result.steps, usage: data.result.usage, cleanup }, null, 2);
    $('result-panel').hidden = !data.result.output_text;
    renderAnalysis($('answer'), data.result.output_text, { durationSeconds: data.source?.duration_seconds, onTimestamp: seconds => {
      if (!previewUrl || previewHash !== data.source?.sha256) { notice('Choose the same local video to play this timestamp. The source hash must match the saved run.'); return; }
      $('source-video').currentTime = seconds; $('source-video').play().catch(() => {}); $('preview-panel').scrollIntoView({ behavior: 'smooth', block: 'center' });
    } });
  }
  return !data.released && !data.recovery_required && data.stage !== 'attention_required' && data.stage !== 'awaiting_upload';
}
async function poll(job = scope()) {
  if (!isCurrent(job)) return;
  clearTimeout(timer);
  try { if (render(await api(`/jobs/${job.job_id}`, { job }), job)) timer = setTimeout(() => poll(job), 5000); }
  catch (error) { if (isCurrent(job)) { notice(`${error.message} Your saved run has not been resubmitted. Use “Check saved run” to retry reading it.`); $('resume').hidden = false; } }
}
async function preview(file) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewHash = null;
  previewUrl = URL.createObjectURL(file); const thisUrl = previewUrl; $('source-video').src = previewUrl; $('preview-panel').hidden = false;
  $('source-summary').textContent = `${file.name} · ${formatBytes(file.size)} · Playback stays in your browser.`;
  if (file.size <= (config?.max_upload_bytes || 104857600)) {
    const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
    if (previewUrl === thisUrl) previewHash = [...new Uint8Array(digest)].map(byte => byte.toString(16).padStart(2, '0')).join('');
  }
}
async function initialize() {
  try {
    config = await api('/config');
    $('unlock').hidden = config.authenticated;
    $('workspace').hidden = !config.authenticated;
    $('limits').textContent = `Up to ${formatBytes(config.max_upload_bytes)} and ${Math.floor(config.max_duration_seconds / 3600)} hours. Context and processing limits also apply; long recordings are not yet validated.`;
    if (current && config.authenticated) { $('resume').hidden = false; $('cancel').hidden = false; await poll(); }
  } catch (error) { notice(error.message); $('unlock-form').querySelector('button').disabled = true; }
}
$('unlock-form').addEventListener('submit', async event => {
  event.preventDefault(); notice();
  try { await api('/session', { method: 'POST', body: { access_code: $('access-code').value } }); $('access-code').value = ''; await initialize(); }
  catch (error) { notice(error.message); }
});
$('video-file').addEventListener('change', () => { const file = $('video-file').files[0]; if (file) previewReady = preview(file); });
$('analysis-form').addEventListener('submit', async event => {
  event.preventDefault(); notice(); const file = $('video-file').files[0];
  if (reservationInFlight || (current && !result?.released)) { notice('Finish or cancel the saved job before starting another.'); return; }
  if (!file || file.size > config.max_upload_bytes) { notice('Choose a video within the upload limit.'); return; }
  const attempt = ++revision;
  reservationInFlight = true;
  let job, transfer;
  $('start').disabled = true; clearTimeout(timer); $('result-panel').hidden = true; $('trace').hidden = true; $('download').hidden = true;
  try {
    await previewReady;
    if (!previewHash || file !== $('video-file').files[0]) throw new Error('The source changed while preparing. Select it again.');
    const input = { filename: file.name, size_bytes: file.size, source_sha256: previewHash, media_kind: $('media-kind').value, question: $('question').value.trim() || null, rights_confirmed: $('rights').checked };
    const pending = JSON.parse(sessionStorage.getItem('argon-pending-reservation') || 'null');
    if (pending && JSON.stringify(pending.input) !== JSON.stringify(input)) throw new Error('An earlier reservation has an unknown outcome. Retry with the same source and question.');
    const reservation = pending || { input, request_id: crypto.randomUUID() };
    sessionStorage.setItem('argon-pending-reservation', JSON.stringify(reservation));
    const reserved = await api('/jobs', { method: 'POST', body: { ...input, request_id: reservation.request_id } });
    if (attempt !== revision) return;
    current = reserved; result = null; job = scope();
    reservationInFlight = false;
    sessionStorage.removeItem('argon-pending-reservation');
    saveJob(); $('cancel').hidden = false; $('resume').hidden = false; $('run-status').textContent = 'uploading'; $('stage-description').textContent = 'Uploading directly to private storage.'; $('upload-progress').hidden = false;
    if (reserved.status !== 'awaiting_upload') { $('upload-progress').hidden = true; await poll(job); return; }
    transfer = { job, controller: new AbortController() };
    activeUpload = transfer;
    $('finish-upload').hidden = true;
    await upload(reserved.upload_path, file, { access: 'private', handleUploadUrl: '/api/upload-token', clientPayload: reserved.upload_capability, multipart: true,
      abortSignal: transfer.controller.signal,
      onUploadProgress: event => { if (isCurrent(job)) $('upload-progress').value = event.percentage; } });
    if (!isCurrent(job)) return;
    $('upload-progress').hidden = true;
    render(await api(`/jobs/${job.job_id}/start`, { method: 'POST', job }), job); await poll(job);
  } catch (error) {
    if (attempt !== revision) return;
    notice(`${error.message} ${job ? 'Check or cancel the saved run before starting again.' : 'Retry the same input to recover its reservation.'}`);
    $('upload-progress').hidden = true; $('start').disabled = Boolean(current && !result?.released);
  } finally {
    if (attempt === revision) reservationInFlight = false;
    if (activeUpload === transfer) activeUpload = null;
  }
});
$('resume').addEventListener('click', () => poll());
$('finish-upload').addEventListener('click', async () => {
  const job = scope();
  if (!isCurrent(job) || activeUpload?.job.job_id === job.job_id) return;
  try { render(await api(`/jobs/${job.job_id}/start`, { method: 'POST', job }), job); await poll(job); }
  catch (error) { if (isCurrent(job)) notice(error.message); }
});
$('cancel').addEventListener('click', async () => {
  if (!current || reservationInFlight) return;
  ++revision; const job = scope(); clearTimeout(timer);
  if (activeUpload?.job.job_id === job.job_id) activeUpload.controller.abort();
  $('start').disabled = true; $('upload-progress').hidden = true;
  try { render(await api(`/jobs/${job.job_id}`, { method: 'DELETE', job }), job); }
  catch (error) { if (isCurrent(job)) notice(error.message); }
});
$('download').addEventListener('click', () => { const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' })); const a = document.createElement('a'); a.href = url; a.download = `argon-${current.job_id}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); });
initialize();
