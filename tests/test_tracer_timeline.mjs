import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { createTracerTimeline } from '../web/tracer/timeline.mjs';
import { binAt, elapsed } from '../web/tracer/source-time.mjs';

const require = createRequire(new URL('../live/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const data = JSON.parse(readFileSync(new URL('../web/tracer/demo.json', import.meta.url)));
// The published page now presents a whole-video event timeline. Keep a small,
// purpose-built DOM here to regression-test the reusable legacy heatmap module.
const html = `<!doctype html><html><body>
  <div id="minuteCaption"><span id="minuteCaptionText"></span></div>
  <div id="zoomableRegion"><div id="activityHeatmap"><canvas id="heatmapCanvas"></canvas></div>
    <div id="timeline"><div id="timelineProgress"></div><div id="timelineMarker"></div></div></div>
  <div id="heatmapLegend"></div><div id="heatmapHover"></div>
  <span id="startLabel"></span><span id="endLabel"></span><span id="zoomLabel"></span>
  <button id="zoomIn"></button><button id="zoomOut"></button><button id="zoomResetBtn"></button>
  <input id="sourceSeek" type="range" min="0" max="218.87" step="0.01">
</body></html>`;

function mount() {
  const dom = new JSDOM(html, { url: 'https://example.test/tracer/', pretendToBeVisual: true });
  const { document } = dom.window;
  const drawn = [];
  const fonts = [];
  const context = {
    scale() {}, clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
    fillText() { fonts.push(this.font); },
    fillRect(...rect) { drawn.push({ color: this.fillStyle, rect }); },
    measureText(text) { return { width: text.length * 4 }; },
  };
  dom.window.HTMLCanvasElement.prototype.getContext = () => context;
  for (const id of ['activityHeatmap', 'zoomableRegion', 'timeline']) {
    document.getElementById(id).getBoundingClientRect = () => ({ left: 0, top: 0, width: 720, height: 300, right: 720, bottom: 300 });
  }
  const seeks = [];
  const timeline = createTracerTimeline({ data, document, onSeek: seconds => seeks.push(seconds) });
  return { dom, document, seeks, timeline, drawn, fonts };
}

test('source intervals include the entire last partial minute without nearest-minute rounding', () => {
  assert.deepEqual([0, 59.99, 60, 119.99, 120, 179.99, 180, 218.86, 218.87].map(value => binAt(data.bins, value)), [0, 0, 1, 1, 2, 2, 3, 3, 3]);
  assert.equal(binAt([], 0), -1);
  assert.equal(binAt(data.bins, NaN), -1);
  assert.equal(elapsed(218.87), '03:38.87');
  assert.equal(elapsed(59.999), '01:00');
});

test('actual upstream caption and report lookup follow selected source bin', () => {
  const { dom, document, timeline } = mount();
  for (const seconds of [0, 59, 60, 179, 180, 218.87]) {
    const selected = timeline.setPosition(seconds);
    assert.equal(selected.index, binAt(data.bins, seconds));
    assert.equal(document.getElementById('minuteCaptionText').textContent, data.bins[selected.index].caption);
    assert.equal(selected.report.filename, data.report.id);
    assert.equal(document.getElementById('sourceSeek').value, String(seconds));
  }
  assert.equal(document.getElementById('endLabel').textContent, '03:38.87');
  assert.equal(document.getElementById('timelineProgress').style.width, '100%');
  dom.window.close();
});

test('upstream heatmap draws the final partial bin at its true source offset', () => {
  const { dom, timeline, drawn, fonts } = mount();
  const bounds = timeline.getViewBounds();
  assert.equal(bounds.fullSpan, 218870);
  const finalX = 180 / 218.87 * 720;
  const finalCells = drawn.filter(item => item.color === '#6e1c00' && Math.abs(item.rect[0] - finalX) < .001);
  assert.equal(finalCells.length, 2); // Head turning and looking at others.
  assert.ok(finalCells.every(item => item.rect[0] < 720 && item.rect[0] + item.rect[2] > 720));
  // The canvas clips at source end, rather than stretching the data to four minutes.
  assert.equal(dom.window.document.getElementById('heatmapCanvas').width, 720);
  assert.equal(fonts.length, 15);
  assert.ok(fonts.every(font => font === '11px sans-serif'));
  dom.window.close();
});

test('timeline click and keyboard source range seek exact seconds', () => {
  const { dom, document, seeks } = mount();
  document.getElementById('activityHeatmap').dispatchEvent(new dom.window.MouseEvent('click', { clientX: 59 / 218.87 * 720, bubbles: true }));
  assert.ok(Math.abs(seeks.at(-1) - 59) < .001);
  const range = document.getElementById('sourceSeek');
  range.value = '218.87';
  range.dispatchEvent(new dom.window.Event('input'));
  assert.equal(seeks.at(-1), 218.87);
  dom.window.close();
});

test('original wheel zoom and added keyboard buttons share the same bounded view', async () => {
  const { dom, document, timeline } = mount();
  document.getElementById('zoomableRegion').dispatchEvent(new dom.window.WheelEvent('wheel', { clientX: 360, deltaY: -1, cancelable: true }));
  assert.ok(timeline.getViewBounds().viewSpan < 218870);
  await new Promise(resolve => dom.window.requestAnimationFrame(resolve));
  document.getElementById('zoomResetBtn').click();
  assert.equal(timeline.getViewBounds().viewSpan, 218870);
  for (let attempt = 0; attempt < 20; attempt++) document.getElementById('zoomIn').click();
  assert.equal(timeline.getViewBounds().viewSpan, 60000);
  assert.equal(document.getElementById('zoomResetBtn').disabled, false);
  assert.ok(!document.getElementById('zoomLabel').textContent.includes('2000'));
  document.getElementById('zoomResetBtn').click();
  assert.equal(timeline.getViewBounds().viewSpan, 218870);
  dom.window.close();
});

test('hover uses containing interval, avoiding the upstream nearest-minute ambiguity', () => {
  const { dom, document } = mount();
  document.getElementById('activityHeatmap').dispatchEvent(new dom.window.MouseEvent('mousemove', { clientX: 59 / 218.87 * 720, clientY: 10 }));
  assert.ok(document.getElementById('heatmapHover').textContent.startsWith('00:00–01:00'));
  assert.ok(!document.getElementById('heatmapHover').textContent.includes('2000'));
  dom.window.close();
});
