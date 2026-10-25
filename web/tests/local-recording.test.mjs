import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createLocalRecording } from '../assets/local-recording.mjs';

const digest = text => createHash('sha256').update(text).digest('hex');

async function until(predicate) {
  for (let count = 0; count < 100; count += 1) {
    if (predicate()) return;
    await new Promise(resolve => setImmediate(resolve));
  }
  assert.fail('Expected recording state was not reached');
}

function harness(t) {
  const input = Object.assign(new EventTarget(), { files: [], value: '' });
  const status = { textContent: '' };
  const useUnverified = Object.assign(new EventTarget(), { hidden: true });
  const ready = [], revoked = [], urls = [];
  let resets = 0;
  t.mock.method(URL, 'createObjectURL', file => {
    const url = `blob:local-${urls.length}`;
    urls.push({ file, url });
    return url;
  });
  t.mock.method(URL, 'revokeObjectURL', url => revoked.push(url));
  const controller = createLocalRecording({ input, status, useUnverified,
    onReset: () => { resets += 1; }, onReady: (url, result) => ready.push({ url, ...result }) });
  const choose = file => {
    input.files = file ? [file] : [];
    input.dispatchEvent(new Event('change'));
  };
  const accept = () => useUnverified.dispatchEvent(new Event('click'));
  return { controller, input, status, useUnverified, ready, urls, revoked, choose, accept,
    resets: () => resets };
}

function delayedFile(text) {
  const bytes = new TextEncoder().encode(text);
  let release, reject;
  const promise = new Promise((resolve, fail) => { release = resolve; reject = fail; });
  return { file: { size: bytes.length, slice: () => ({ arrayBuffer: () => promise }) },
    release: () => release(bytes.buffer), reject };
}

test('an exact source match binds only after hashing and leaves provenance unchanged', async t => {
  const h = harness(t);
  const source = Object.freeze({ sha256: digest('original') });
  h.controller.selectSource(source);
  h.choose(new Blob(['original']));
  assert.equal(h.ready.length, 0);
  assert.equal(h.resets(), 2);
  await until(() => h.ready.length === 1);
  assert.deepEqual(h.ready[0], { url: 'blob:local-0', verified: true });
  assert.equal(h.useUnverified.hidden, true);
  assert.equal(h.status.textContent, 'Exact source match. Stays on this device.');
  assert.equal(source.sha256, digest('original'));
});

test('a different file requires explicit opt-in and keeps alignment status visible', async t => {
  const h = harness(t);
  h.controller.selectSource({ sha256: digest('original') });
  const copy = new Blob(['reencoded copy']);
  h.choose(copy);
  await until(() => !h.useUnverified.hidden);
  assert.equal(h.ready.length, 0);
  assert.equal(h.urls.length, 0);
  h.accept();
  assert.deepEqual(h.ready, [{ url: 'blob:local-0', verified: false }]);
  assert.equal(h.urls[0].file, copy);
  assert.equal(h.useUnverified.hidden, true);
  assert.equal(h.status.textContent, 'Different source copy · alignment unverified. Stays on this device.');
  h.accept();
  assert.equal(h.ready.length, 1);
});

test('switching episode cancels stale hash results and progress', async t => {
  const h = harness(t), slow = delayedFile('old');
  h.controller.selectSource({ sha256: digest('old') });
  h.choose(slow.file);
  h.controller.selectSource({ sha256: digest('new') });
  const currentStatus = h.status.textContent;
  slow.release();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.ready.length, 0);
  assert.equal(h.status.textContent, currentStatus);
  assert.equal(h.useUnverified.hidden, true);
  h.choose(new Blob(['new']));
  await until(() => h.ready.length === 1);
  assert.equal(h.ready[0].verified, true);
});

test('choosing another file cancels the prior read and cannot replace the new selection', async t => {
  const h = harness(t), slow = delayedFile('old');
  h.controller.selectSource({ sha256: digest('new') });
  h.choose(slow.file);
  h.choose(new Blob(['new']));
  await until(() => h.ready.length === 1);
  slow.release();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.ready.length, 1);
  assert.equal(h.status.textContent, 'Exact source match. Stays on this device.');
  assert.equal(h.useUnverified.hidden, true);
});

test('replacement and clear revoke each old URL and remove pending opt-in', async t => {
  const h = harness(t);
  h.controller.selectSource({ sha256: digest('original') });
  h.choose(new Blob(['original']));
  await until(() => h.ready.length === 1);
  h.choose(new Blob(['copy']));
  assert.deepEqual(h.revoked, ['blob:local-0']);
  await until(() => !h.useUnverified.hidden);
  h.controller.clear();
  h.accept();
  assert.equal(h.ready.length, 1);
  assert.equal(h.useUnverified.hidden, true);
  assert.equal(h.input.value, '');
  h.choose(new Blob(['original']));
  await until(() => h.ready.length === 2);
  h.controller.selectSource({ sha256: digest('other episode') });
  assert.deepEqual(h.revoked, ['blob:local-0', 'blob:local-1']);
});

test('file read failure cannot enable playback and stale errors cannot erase a newer match', async t => {
  const h = harness(t), broken = delayedFile('broken');
  h.controller.selectSource({ sha256: digest('original') });
  h.choose(broken.file);
  broken.reject(new Error('File unavailable'));
  await until(() => /Could not read/.test(h.status.textContent));
  assert.equal(h.ready.length, 0);
  assert.equal(h.useUnverified.hidden, true);
  const oldFailure = delayedFile('old');
  h.choose(oldFailure.file);
  h.choose(new Blob(['original']));
  await until(() => h.ready.length === 1);
  oldFailure.reject(new Error('Old read failed'));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.status.textContent, 'Exact source match. Stays on this device.');
});

test('missing source identity never produces a verified match', async t => {
  const h = harness(t);
  h.controller.selectSource({});
  h.choose(new Blob(['copy']));
  await until(() => !h.useUnverified.hidden);
  assert.equal(h.ready.length, 0);
  h.accept();
  assert.equal(h.ready[0].verified, false);
});
