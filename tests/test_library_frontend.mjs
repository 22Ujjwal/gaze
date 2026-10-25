import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const { JSDOM } = createRequire(new URL('../live/package.json', import.meta.url))('jsdom');
const html = await readFile(new URL('../web/library/index.html', import.meta.url), 'utf8');
const bundle = await build({
  entryPoints: [fileURLToPath(new URL('../web/library/app.js', import.meta.url))],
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
  events: [{ start_seconds: 30, title: `Observation ${number}`, summary: `Saved event ${number}` }],
  model: 'saved-model', run: { total_tokens: 100, remote_cleanup: 'deletion_accepted' },
  report: { markdown: `Saved episode ${number} report at 00:30.` },
});

async function until(check) {
  for (let i = 0; i < 100; i++) {
    if (check()) return;
    await new Promise(resolve => setImmediate(resolve));
  }
  assert.fail('Expected library state was not reached');
}

async function harness(t, { head = async () => ({ ok: false, headers: new Headers() }),
  origin = 'http://127.0.0.1:8100', episodes = Array.from({ length: 6 }, (_, i) => episode(i + 1)) } = {}) {
  const dom = new JSDOM(html, { url: `${origin}/library/`, runScripts: 'outside-only' });
  t.after(() => dom.window.close());
  const w = dom.window, calls = [], objectUrls = [], revokedUrls = [];
  w.HTMLElement.prototype.scrollIntoView = () => {};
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
    if (path === '/tracer/season.json') return { ok: true, json: async () => ({
      kind: 'saved_whole_video_season', default_episode: 's01e01', episodes,
    }) };
    return head(path, options);
  };
  w.eval(bundle.outputFiles[0].text);
  const $ = id => w.document.getElementById(id);
  await until(() => !$('episodeDetail').hidden);
  const chooseFile = file => {
    Object.defineProperty($('localRecording'), 'files', { configurable: true, value: [file] });
    $('localRecording').dispatchEvent(new w.Event('change'));
  };
  return { w, $, calls, objectUrls, revokedUrls, chooseFile };
}

test('missing local originals retain the saved analysis without a broken player or seek buttons', async t => {
  const h = await harness(t);
  await until(() => h.$('libraryAvailabilityTitle').textContent === 'Original video unavailable');
  assert.equal(h.$('libraryVideoFrame').hidden, true);
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
  assert.match(h.$('libraryReport').textContent, /Saved episode 1 report/);
  assert.equal(h.$('resultHash').textContent, '1'.repeat(64));
  assert.equal(h.$('eventList').querySelector('button').disabled, true);
  assert.equal(h.$('libraryReport').querySelector('.timestamp'), null);
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[1].method, 'HEAD');
  assert.equal(h.calls[1].path, '/tracer/source-s01e01.mp4');
  assert.equal(h.calls[1].cache, 'no-store');
});

test('an available original enables only the selected episode playback and timestamp controls', async t => {
  const h = await harness(t, { head: async () => ({ ok: true,
    headers: new Headers({ 'Content-Type': 'video/mp4' }),
    arrayBuffer: () => assert.fail('An availability check must not read video bytes'),
  }) });
  await until(() => !h.$('libraryVideoFrame').hidden);
  assert.equal(h.$('libraryVideo').getAttribute('src'), '/tracer/source-s01e01.mp4');
  assert.equal(h.$('eventList').querySelector('button').disabled, false);
  assert.ok(h.$('libraryReport').querySelector('.timestamp'));
  h.$('libraryVideo').dispatchEvent(new h.w.Event('error'));
  assert.equal(h.$('libraryVideoFrame').hidden, true);
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
  assert.equal(h.$('eventList').querySelector('button').disabled, true);
  assert.match(h.$('libraryReport').textContent, /Saved episode 1 report/);
});

test('public library keeps saved results without probing private source URLs', async t => {
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app' });
  assert.equal(h.calls.length, 1);
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
  assert.equal(h.$('libraryAvailabilityTitle').textContent, 'Original video not published');
  assert.match(h.$('libraryReport').textContent, /Saved episode 1 report/);
});

test('an HTML fallback cannot masquerade as an available video', async t => {
  const h = await harness(t, { head: async () => ({ ok: true,
    headers: new Headers({ 'Content-Type': 'text/html' }),
  }) });
  await until(() => h.$('libraryAvailabilityTitle').textContent === 'Original video unavailable');
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
});

test('a stale availability check cannot replace the new episode or source', async t => {
  let completeFirst;
  const h = await harness(t, { head: async path => path.includes('s01e01')
    ? new Promise(resolve => { completeFirst = resolve; })
    : { ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) },
  });
  h.$('episodeShelf').querySelectorAll('button')[1].click();
  await until(() => !h.$('libraryVideoFrame').hidden);
  assert.equal(h.calls[1].signal.aborted, true);
  completeFirst({ ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.$('libraryVideo').getAttribute('src'), '/tracer/source-s01e02.mp4');
  assert.match(h.$('libraryReport').textContent, /Saved episode 2 report/);
  assert.equal(h.$('resultHash').textContent, '2'.repeat(64));
});

test('an unsafe source path is not probed or replaced with an unrelated job source', async t => {
  const episodes = Array.from({ length: 6 }, (_, i) => episode(i + 1));
  episodes[0].source.local_video = '../../api/hosted/local-source.mp4';
  const h = await harness(t, { episodes });
  assert.equal(h.calls.length, 1);
  assert.equal(h.$('libraryAvailabilityTitle').textContent, 'Original video unavailable');
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
});

test('public library requires opt-in for a different copy and enables local event and report seeking', async t => {
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app' });
  const file = new Blob(['a different local encoding']);
  h.chooseFile(file);
  await until(() => !h.$('useUnverifiedRecording').hidden);
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
  assert.equal(h.$('eventList').querySelector('button').disabled, true);
  assert.equal(h.objectUrls.length, 0);
  h.$('useUnverifiedRecording').click();
  assert.equal(h.$('libraryVideo').getAttribute('src'), 'blob:local-recording-0');
  assert.equal(h.objectUrls[0].file, file);
  assert.equal(h.$('libraryVideoFrame').hidden, false);
  assert.match(h.$('localRecordingStatus').textContent, /alignment unverified/);
  assert.match(h.$('playbackLabel').textContent, /alignment unverified/);
  assert.equal(h.$('resultHash').textContent, '1'.repeat(64));
  Object.defineProperty(h.$('libraryVideo'), 'readyState', { configurable: true, value: 1 });
  h.$('eventList').querySelector('button').click();
  assert.equal(h.$('libraryVideo').currentTime, 30);
  h.$('libraryVideo').currentTime = 0;
  h.$('libraryReport').querySelector('.timestamp').click();
  assert.equal(h.$('libraryVideo').currentTime, 30);
  assert.equal(h.calls.length, 1, 'Only the saved season JSON is fetched');
  h.$('episodeShelf').querySelectorAll('button')[1].click();
  assert.deepEqual(h.revokedUrls, ['blob:local-recording-0']);
  assert.equal(h.$('libraryVideo').hasAttribute('src'), false);
  assert.equal(h.$('libraryVideoFrame').hidden, true);
  assert.equal(h.$('eventList').querySelector('button').disabled, true);
  assert.equal(h.$('libraryReport').querySelector('.timestamp'), null);
  assert.equal(h.$('resultHash').textContent, '2'.repeat(64));
  assert.equal(h.calls.length, 1, 'Changing episodes does not upload or fetch a private recording');
});

test('public library automatically binds an exact source while preserving the saved source identity', async t => {
  const episodes = Array.from({ length: 6 }, (_, i) => episode(i + 1));
  const hash = createHash('sha256').update('exact recording').digest('hex');
  episodes[0].source.sha256 = hash;
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app', episodes });
  h.chooseFile(new Blob(['exact recording']));
  await until(() => h.$('libraryVideo').hasAttribute('src'));
  assert.equal(h.$('libraryVideo').getAttribute('src'), 'blob:local-recording-0');
  assert.equal(h.$('useUnverifiedRecording').hidden, true);
  assert.match(h.$('playbackLabel').textContent, /Verified source/);
  assert.equal(h.$('resultHash').textContent, hash);
  assert.equal(episodes[0].source.sha256, hash);
  assert.equal(h.calls.length, 1);
});

test('a pending localhost source check cannot replace a user-selected library recording', async t => {
  let finishHead;
  const h = await harness(t, { head: () => new Promise(resolve => { finishHead = resolve; }) });
  h.chooseFile(new Blob(['selected local copy']));
  assert.equal(h.calls[1].signal.aborted, true);
  await until(() => !h.$('useUnverifiedRecording').hidden);
  h.$('useUnverifiedRecording').click();
  finishHead({ ok: true, headers: new Headers({ 'Content-Type': 'video/mp4' }) });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.$('libraryVideo').getAttribute('src'), 'blob:local-recording-0');
  assert.match(h.$('playbackLabel').textContent, /alignment unverified/);
  assert.equal(h.$('resultHash').textContent, '1'.repeat(64));
  assert.equal(h.calls.length, 2, 'Only the season JSON and pre-existing HEAD were requested');
});

test('changing the episode or local copy cancels deferred playback from the previous recording', async t => {
  const h = await harness(t, { origin: 'https://argon-hospital.vercel.app' });
  const video = h.$('libraryVideo');
  let playCalls = 0;
  video.play = async () => { playCalls += 1; };
  async function openCopy(text) {
    h.chooseFile(new Blob([text]));
    await until(() => !h.$('useUnverifiedRecording').hidden);
    h.$('useUnverifiedRecording').click();
  }
  await openCopy('first episode');
  h.$('eventList').querySelector('button').click();
  assert.equal(typeof video.onloadedmetadata, 'function');
  h.$('episodeShelf').querySelectorAll('button')[1].click();
  await openCopy('second episode');
  assert.equal(video.onloadedmetadata, null);
  video.dispatchEvent(new h.w.Event('loadedmetadata'));
  assert.equal(video.currentTime, 0, 'Old requested seek must not move the new episode');
  assert.equal(playCalls, 0);

  Object.defineProperty(video, 'readyState', { configurable: true, value: 1 });
  Object.defineProperty(video, 'seeking', { configurable: true, value: true });
  h.$('eventList').querySelector('button').click();
  assert.equal(typeof video.onseeked, 'function');
  await openCopy('replacement encoding of second episode');
  assert.equal(video.onseeked, null);
  video.dispatchEvent(new h.w.Event('seeked'));
  assert.equal(playCalls, 0, 'Old seek completion must not autoplay the replacement file');
  assert.equal(h.$('resultHash').textContent, '2'.repeat(64));
  assert.equal(h.calls.length, 1);
});
