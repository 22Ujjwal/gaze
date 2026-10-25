import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const { JSDOM } = createRequire(new URL('../live/package.json', import.meta.url))('jsdom');
const shell = await readFile(new URL('../web/assets/shell.js', import.meta.url), 'utf8');
async function settle() { await new Promise(resolve => setTimeout(resolve, 35)); }
async function harness(t, page, { hash = '', prepare = () => {}, wide = true } = {}) {
  const html = await readFile(new URL(`../web/${page ? `${page}/` : ''}index.html`, import.meta.url), 'utf8');
  const dom = new JSDOM(html, {
    url: `http://127.0.0.1:8100/${page ? `${page}/` : ''}${hash}`,
    runScripts: 'outside-only', pretendToBeVisual: true,
  });
  t.after(() => dom.window.close());
  const w = dom.window, $ = id => w.document.getElementById(id);
  w.matchMedia = () => ({ matches: wide, addEventListener() {} });
  w.scrollTo = () => {};
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.HTMLMediaElement.prototype.pause = function () { this.dataset.playing = 'false'; };
  prepare(w, $);
  w.eval(shell);
  await settle();
  const active = () => w.document.querySelector('.rail-panels a[aria-current]')?.getAttribute('href');
  const choose = key => w.document.querySelector(`.rail-panels a[href="#${key}"]`).click();
  return { w, $, active, choose };
}

test('case links resolve to the deepest panel before and after asynchronous content appears', async t => {
  const h = await harness(t, 'cases', { hash: '#inspection' });
  h.$('case-workspace').hidden = false;
  await settle();
  assert.equal(h.active(), '#inspect');
  assert.equal(h.$('inspection').hasAttribute('data-off'), false);
  h.w.location.hash = '#inspection-note';
  await settle();
  assert.equal(h.active(), '#inspect');
  h.choose('watch');
  h.$('inspection-jump').click();
  await settle();
  assert.equal(h.active(), '#inspect');
});

test('analyze errors stay visible and clips take priority when summary arrives alongside or after them', async t => {
  const h = await harness(t, 'analyze', { prepare: (w, $) => {
    $('unlock').hidden = true;
    $('workspace').hidden = false;
  } });
  h.$('notice').textContent = 'A provider request failed. Inspect the saved result.';
  assert.equal(h.$('notice').hasAttribute('data-off'), false);
  h.$('run-panel').hidden = false;
  await settle();
  assert.equal(h.active(), '#run');
  h.$('parallel-panel').hidden = false;
  h.$('result-panel').hidden = false;
  await settle();
  assert.equal(h.active(), '#clips');
  assert.equal(h.$('parallel-panel').hasAttribute('data-off'), false);
  assert.equal(h.$('notice').hasAttribute('data-off'), false);
  h.$('result-panel').hidden = true;
  await settle();
  h.$('result-panel').hidden = false;
  await settle();
  assert.equal(h.active(), '#clips');
  for (const key of ['video', 'run', 'clips', 'answer']) {
    h.choose(key);
    assert.equal(h.$('notice').hasAttribute('data-off'), false);
  }
});

test('Features and Sources retain their sidebar panels under More without initialization errors', async t => {
  for (const page of ['features', 'sources']) {
    const h = await harness(t, page);
    assert.ok(h.w.document.querySelector('.rail-more .rail-panels'));
    const link = h.w.document.querySelector('.rail-panels a[href="#notes"], .rail-panels a[href="#test"]');
    assert.ok(link);
    link.click();
    assert.equal(h.active(), link.getAttribute('href'));
  }
});

test('opening an original from a case clip pauses the clip but not the newly selected original', async t => {
  const h = await harness(t, 'cases', { prepare: (w, $) => {
    $('case-workspace').hidden = false;
    $('source-video').hidden = false;
    const clip = w.document.createElement('video');
    clip.id = 'test-clip';
    const button = w.document.createElement('button');
    button.dataset.sourceSeek = '';
    button.id = 'test-source-seek';
    button.onclick = () => { $('source-video').dataset.playing = 'true'; };
    $('inspection-output').append(clip, button);
  } });
  h.choose('inspect');
  h.$('test-clip').dataset.playing = 'true';
  h.$('test-source-seek').click();
  await settle();
  assert.equal(h.active(), '#watch');
  assert.equal(h.$('source-video').dataset.playing, 'true');
  assert.equal(h.$('test-clip').dataset.playing, 'false');
});

test('library event navigation does not pause the original through its shared parent', async t => {
  const h = await harness(t, 'library', { prepare: (w, $) => {
    $('episodeDetail').hidden = false;
    $('libraryVideoFrame').hidden = false;
    const button = w.document.createElement('button');
    button.id = 'test-event';
    button.onclick = () => { $('libraryVideo').dataset.playing = 'true'; };
    $('eventList').append(button);
  } });
  h.choose('events');
  h.$('test-event').click();
  await settle();
  assert.equal(h.active(), '#watch');
  assert.equal(h.$('libraryVideo').dataset.playing, 'true');
});

test('overview workflow deep links and mobile content visibility remain intact', async t => {
  const overview = await harness(t, '', { hash: '#workflow' });
  assert.equal(overview.active(), '#how');
  assert.equal(overview.$('workflow').hasAttribute('data-off'), false);
  const mobile = await harness(t, 'cases', { wide: false, prepare: (w, $) => {
    $('case-workspace').hidden = false;
  } });
  mobile.choose('inspect');
  assert.equal(mobile.w.document.documentElement.classList.contains('has-panels'), false);
  assert.equal(mobile.$('inspection').hasAttribute('data-off'), false);
  assert.equal(mobile.w.document.querySelector('.source-grid').hasAttribute('data-off'), false);
});
