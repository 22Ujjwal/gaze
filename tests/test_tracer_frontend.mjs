import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const { JSDOM } = createRequire(new URL('../live/package.json', import.meta.url))('jsdom');
const html = await readFile(new URL('../web/tracer/index.html', import.meta.url), 'utf8');
const bundle = await build({
  entryPoints: [fileURLToPath(new URL('../web/tracer/app.js', import.meta.url))],
  bundle: true, write: false, format: 'iife', platform: 'browser',
  plugins: [{ name: 'shared-renderer', setup(builder) {
    builder.onResolve({ filter: /^\.\.\/assets\/state\.mjs$/ }, () => ({
      path: fileURLToPath(new URL('../live/assets/state.mjs', import.meta.url)),
    }));
  } }],
});

const episode = number => ({
  id: `s01e0${number}`,
  source: { title: `Episode ${number}`, duration_seconds: 3000, sha256: String(number).repeat(64),
    local_video: `source-s01e0${number}.mp4` },
  events: [0, 30].map((at, i) => ({ start_seconds: at, end_seconds: at + 30,
    title: `Observation ${number}-${i}`, short_title: `Event ${i}`, summary: `Saved event ${number}-${i}`, tags: ['saved'] })),
  model: 'saved-model', run: { total_tokens: 100, remote_cleanup: 'deletion_accepted' },
  report: { markdown: `Saved episode ${number} report at 00:30.` },
});
async function until(check) {
  for (let i = 0; i < 100; i++) {
    if (check()) return;
    await new Promise(resolve => setImmediate(resolve));
  }
  assert.fail('Expected timeline state was not reached');
}
async function harness(t, { head = async () => ({ ok: false, headers: new Headers() }),
  origin = 'http://127.0.0.1:8100', episodes = Array.from({ length: 6 }, (_, i) => episode(i + 1)) } = {}) {
  const dom = new JSDOM(html, { url: `${origin}/tracer/`, runScripts: 'outside-only' });
  t.after(() => dom.window.close());
  const w = dom.window, calls = [], objectUrls = [], revokedUrls = [];
  w.HTMLMediaElement.prototype.pause = () => {};
  w.HTMLMediaElement.prototype.load = () => {};
  w.HTMLMediaElement.prototype.play = async () => {};
  w.URL.createObjectURL = file => {
    const url = `blob:local-recording-${objectUrls.length}`;
    objectUrls.push({ file, url });
    return url;
  };
  w.URL.revokeObjectURL = url => revokedUrls.push(url);
  w.fetch = async (path, options = {}) => {
    calls.push({ path, ...options });
    if (path === './season.json') return { ok: true, json: async () => ({
      kind: 'saved_whole_video_season', default_episode: 's01e01',
      episodes,
    }) };
    return head(path, options);
  };
  w.eval(bundle.outputFiles[0].text);
  const $ = id => w.document.getElementById(id);
  await until(() => $('episodeSelect').options.length === 6);
  const chooseFile = file => {
    Object.defineProperty($('localRecording'), 'files', { configurable: true, value: [file] });
    $('localRecording').dispatchEvent(new w.Event('change'));
  };
  return { w, $, calls, objectUrls, revokedUrls, chooseFile };
}

test('missing local originals preserve interactive text timeline and report without broken playback', async t => {
  const h = await harness(t);
  await until(() => h.$('sourceAvailabilityTitle').textContent === 'Original video unavailable');
  assert.equal(h.$('localVideoFrame').hidden, true);
  assert.equal(h.$('sourcePlayer').hasAttribute('src'), false);
  assert.equal(h.calls[1].method, 'HEAD');
  assert.equal(h.calls[1].path, '/tracer/source-s01e01.mp4');
  h.$('eventButtons').children[1].click();
  assert.equal(h.$('captionHeading').textContent, 'Observation 1-1');
  assert.equal(h.$('sourceSeek').value, '30');
  assert.match(h.$('reportBody').textContent, /Saved episode 1 report/);
  h.$('sourceSeek').value = '0';
  h.$('sourceSeek').dispatchEvent(new h.w.Event('input'));
  assert.equal(h.$('captionHeading').textContent, 'Observation 1-0');
});

test('available exact episode playback follows timeline and fails back to text if media cannot play', async t => {
  const h = await harness(t, { head: async () => ({ ok: true,
    headers: new Headers({ 'Content-Type': 'video/mp4' }),
    arrayBuffer: () => assert.fail('HEAD must not download the original'),
  }) });
  await until(() => !h.$('localVideoFrame').hidden);
  assert.equal(h.$('sourcePlayer').getAttribute('src'), '/tracer/source-s01e01.mp4');
  h.$('eventButtons').children[1].click();
  assert.equal(h.$('sourcePlayer').currentTime, 30);
  h.$('sourcePlayer').dispatchEvent(new h.w.Event('error'));
  assert.equal(h.$('localVideoFrame').hidden, true);
  assert.equal(h.$('sourcePlayer').hasAttribute('src'), false);
  h.$('eventButtons').children[0].click();
  assert.equal(h.$('captionHeading').textContent, 'Observation 1-0');
});

test('public timeline never probes private originals and HTML fallback is not a playable original', async t => {
  const publicPage = await harness(t, { origin: 'https://argon-hospital.vercel.app' });
  assert.equal(publicPage.calls.length, 1);
  assert.equal(publicPage.$('sourceAvailabilityTitle').textContent, 'Original video not published');
  const local = await harness(t, { head: async () => ({ ok: true,
    headers: new Headers({ 'Content-Type': 'text/html' }),
  }) });
  await until(() => local.$('sourceAvailabilityTitle').textContent === 'Original video unavailable');
  assert.equal(local.$('sourcePlayer').hasAttribute('src'), false);
});

test('switching episodes aborts old checks and cannot attach an unrelated source to the new analysis', async t => {
  let completeFirst;
  const h = await harness(t, { head: async path => path.includes('s01e01')
    ? new Promise(resolve => { completeFirst = resolve; })
    : { ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) },
  });
  h.$('episodeSelect').value = 's01e02';
  h.$('episodeSelect').dispatchEvent(new h.w.Event('change'));
  await until(() => !h.$('localVideoFrame').hidden);
  assert.equal(h.calls[1].signal.aborted, true);
  completeFirst({ ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.$('sourcePlayer').getAttribute('src'), '/tracer/source-s01e02.mp4');
  assert.equal(h.$('captionHeading').textContent, 'Observation 2-0');
  assert.match(h.$('reportBody').textContent, /Saved episode 2 report/);
  assert.equal(h.$('sourceHash').textContent, '2'.repeat(64));
});

test('public timeline plays an explicitly selected different copy without uploading or changing provenance', async t => {
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app' });
  const file = new Blob(['a different local encoding']);
  h.chooseFile(file);
  await until(() => !h.$('useUnverifiedRecording').hidden);
  assert.equal(h.$('sourcePlayer').hasAttribute('src'), false);
  assert.equal(h.objectUrls.length, 0);
  h.$('useUnverifiedRecording').click();
  assert.equal(h.$('sourcePlayer').getAttribute('src'), 'blob:local-recording-0');
  assert.equal(h.objectUrls[0].file, file);
  assert.equal(h.$('localVideoFrame').hidden, false);
  assert.match(h.$('localRecordingStatus').textContent, /alignment unverified/);
  assert.match(h.$('playbackState').textContent, /alignment unverified/);
  assert.equal(h.$('sourceHash').textContent, '1'.repeat(64));
  h.$('eventButtons').children[1].click();
  assert.equal(h.$('sourcePlayer').currentTime, 30);
  assert.equal(h.$('captionHeading').textContent, 'Observation 1-1');
  h.$('sourcePlayer').currentTime = 0;
  h.$('reportBody').querySelector('.timestamp').click();
  assert.equal(h.$('sourcePlayer').currentTime, 30);
  assert.equal(h.calls.length, 1, 'Only the saved season JSON is fetched');
  h.$('episodeSelect').value = 's01e02';
  h.$('episodeSelect').dispatchEvent(new h.w.Event('change'));
  assert.deepEqual(h.revokedUrls, ['blob:local-recording-0']);
  assert.equal(h.$('sourcePlayer').hasAttribute('src'), false);
  assert.equal(h.$('localVideoFrame').hidden, true);
  assert.equal(h.$('useUnverifiedRecording').hidden, true);
  assert.equal(h.$('sourceHash').textContent, '2'.repeat(64));
  assert.equal(h.calls.length, 1, 'Changing episodes does not upload or fetch a private recording');
});

test('public timeline verifies an exact selected source without requiring mismatch consent', async t => {
  const episodes = Array.from({ length: 6 }, (_, i) => episode(i + 1));
  const hash = createHash('sha256').update('exact recording').digest('hex');
  episodes[0].source.sha256 = hash;
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app', episodes });
  h.chooseFile(new Blob(['exact recording']));
  await until(() => h.$('sourcePlayer').hasAttribute('src'));
  assert.equal(h.$('sourcePlayer').getAttribute('src'), 'blob:local-recording-0');
  assert.equal(h.$('useUnverifiedRecording').hidden, true);
  assert.match(h.$('playbackState').textContent, /Verified source/);
  assert.equal(h.$('sourceHash').textContent, hash);
  assert.equal(episodes[0].source.sha256, hash);
  assert.equal(h.calls.length, 1);
});

test('a pending localhost source check cannot replace a user-selected timeline recording', async t => {
  let finishHead;
  const h = await harness(t, { head: () => new Promise(resolve => { finishHead = resolve; }) });
  h.chooseFile(new Blob(['selected local copy']));
  assert.equal(h.calls[1].signal.aborted, true);
  await until(() => !h.$('useUnverifiedRecording').hidden);
  h.$('useUnverifiedRecording').click();
  finishHead({ ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.$('sourcePlayer').getAttribute('src'), 'blob:local-recording-0');
  assert.match(h.$('playbackState').textContent, /alignment unverified/);
  assert.equal(h.$('sourceHash').textContent, '1'.repeat(64));
  assert.equal(h.calls.length, 2, 'Only the season JSON and pre-existing HEAD were requested');
});
