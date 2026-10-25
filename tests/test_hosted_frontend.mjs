import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { webcrypto } from 'node:crypto';
import { build } from 'esbuild';

const { JSDOM } = createRequire(new URL('../live/package.json', import.meta.url))('jsdom');
const html = await readFile(new URL('../web/analyze/index.html', import.meta.url), 'utf8');
const bundle = await build({ entryPoints: [fileURLToPath(new URL('../web/analyze/app.js', import.meta.url))],
  bundle: true, write: false, format: 'iife', platform: 'browser', plugins: [{ name: 'fake-upload', setup(build) {
    build.onResolve({ filter: /^@vercel\/blob\/client$/ }, () => ({ path: 'upload', namespace: 'test' }));
    build.onLoad({ filter: /.*/, namespace: 'test' }, () => ({ contents: 'export const upload = (...args) => window.testUpload(...args);' }));
  } }] });

function deferred() { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return { promise, resolve, reject }; }
async function until(condition) {
  for (let i = 0; i < 100; i++) { if (condition()) return; await new Promise(resolve => setImmediate(resolve)); }
  assert.fail('Expected asynchronous UI condition was not reached');
}
function state(id, status, released = false) { return { job_id: id, status, stage: released ? 'finished' : status,
  released, result: null, cleanup: {}, question: null }; }

async function harness(t, overrides = {}) {
  const dom = new JSDOM(html, { url: 'https://argon-hospital.vercel.app/analyze/', runScripts: 'outside-only' });
  t.after(() => dom.window.close());
  const w = dom.window, calls = [], uploads = [];
  Object.defineProperty(w.crypto, 'subtle', { value: webcrypto.subtle });
  w.URL.createObjectURL = () => 'blob:test-source'; w.URL.revokeObjectURL = () => {};
  w.testUpload = (path, file, options) => { const pending = deferred(); uploads.push({ path, file, options, ...pending }); return pending.promise; };
  let next = 0;
  w.fetch = async (path, options = {}) => {
    const call = { path, method: options.method || 'GET', headers: options.headers || {}, body: options.body ? JSON.parse(options.body) : null };
    calls.push(call);
    let data;
    if (path.endsWith('/config')) data = { authenticated: true, model: 'gemini-4-argon', max_upload_bytes: 1000000, max_duration_seconds: 10800 };
    else if (overrides.fetch && (data = await overrides.fetch(call)) !== undefined) { /* Override selected calls. */ }
    else if (path === '/api/hosted/jobs') { const id = `job-${++next}`; data = { job_id: id, job_token: `token-${id}`, upload_path: `source-${id}`, upload_capability: 'grant', status: 'awaiting_upload' }; }
    else if (call.method === 'DELETE') data = state(path.split('/').at(-1), 'cancelled', true);
    else if (path.endsWith('/start')) data = state(path.split('/').at(-2), 'processing');
    else data = state(path.split('/').at(-1), 'completed', true);
    return { ok: true, status: 200, json: async () => data };
  };
  w.eval(bundle.outputFiles[0].text);
  await until(() => !w.document.getElementById('workspace').hidden);
  const $ = id => w.document.getElementById(id);
  $('rights').checked = true;
  function select(name) {
    const bytes = new TextEncoder().encode(name);
    const file = { name: `${name}.mp4`, size: bytes.byteLength, arrayBuffer: async () => bytes.buffer };
    Object.defineProperty($('video-file'), 'files', { configurable: true, value: [file] });
    $('video-file').dispatchEvent(new w.Event('change'));
  }
  function submit() { $('analysis-form').dispatchEvent(new w.Event('submit', { bubbles: true, cancelable: true })); }
  return { w, $, calls, uploads, select, submit };
}

test('cancelled upload and stale poll cannot start or render a newer job', async t => {
  const oldPoll = deferred(); let holdOldPoll = true;
  const h = await harness(t, { fetch: call => {
    if (call.path === '/api/hosted/jobs/job-1' && call.method === 'GET' && holdOldPoll) return oldPoll.promise;
  } });
  h.select('first'); h.submit(); await until(() => h.uploads.length === 1);
  h.$('resume').click(); await until(() => h.calls.some(c => c.path.endsWith('job-1') && c.method === 'GET'));
  h.$('cancel').click(); await until(() => h.$('start').disabled === false);
  assert.equal(h.uploads[0].options.abortSignal.aborted, true);
  h.select('second'); h.submit(); await until(() => h.uploads.length === 2);
  // Simulate an upload implementation whose completion races with abort.
  h.uploads[0].resolve({}); holdOldPoll = false; oldPoll.resolve(state('job-1', 'failed', true));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.calls.filter(c => c.path.endsWith('/start')).length, 0);
  assert.equal(h.$('run-status').textContent, 'uploading');
  assert.equal(h.$('start').disabled, true);
  assert.equal(h.uploads[1].options.abortSignal.aborted, false);
  h.uploads[1].resolve({}); await until(() => h.$('run-status').textContent === 'completed');
  const starts = h.calls.filter(c => c.path.endsWith('/start'));
  assert.deepEqual(starts.map(c => c.path), ['/api/hosted/jobs/job-2/start']);
  assert.equal(starts[0].headers['X-Argon-Job-Token'], 'token-job-2');
  const deleted = h.calls.find(c => c.method === 'DELETE');
  assert.equal(deleted.headers['X-Argon-Job-Token'], 'token-job-1');
});

test('uncertain reservation retries reuse the same request ID and source hash', async t => {
  let first = true;
  const h = await harness(t, { fetch: call => {
    if (call.path === '/api/hosted/jobs' && first) { first = false; throw new Error('Connection lost'); }
  } });
  h.select('same'); h.submit(); await until(() => h.$('notice').textContent.includes('Connection lost'));
  assert.equal(h.$('start').disabled, false);
  h.submit(); await until(() => h.uploads.length === 1);
  const reservations = h.calls.filter(c => c.path === '/api/hosted/jobs');
  assert.equal(reservations.length, 2);
  assert.equal(reservations[0].body.request_id, reservations[1].body.request_id);
  assert.match(reservations[1].body.source_sha256, /^[a-f0-9]{64}$/);
  h.uploads[0].resolve({}); await until(() => h.$('run-status').textContent === 'completed');
});
