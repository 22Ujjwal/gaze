import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { createDocumentaryTimeline } from '../web/documentary/events.mjs';
import { clock, validTime, eventsForViewer } from '../web/documentary/model.mjs';

const require = createRequire(new URL('../live/package.json', import.meta.url));
const { JSDOM } = require('jsdom');
const html = readFileSync(new URL('../web/documentary/index.html', import.meta.url), 'utf8');
const fixture = {
  source: { duration_seconds: 7565.761 },
  analysis: {
    patient_threads: [
      { id: 'a', label: 'Storyline A', continuity_basis: 'Explicit reference in this synthetic test.' },
      { id: 'b', label: '<img src=x onerror="window.pwned=true">', continuity_basis: 'Uncertain.' },
    ],
    events: [
      { id: 'one', start_seconds: 10, end_seconds: 20, thread_id: 'a', category: 'assessment', evidence_type: 'visible', summary: 'A synthetic visible assessment.', uncertainty: 'Timing is approximate.' },
      { id: 'two', start_seconds: 3601.5, end_seconds: null, thread_id: 'b', category: 'discussion', evidence_type: 'audible', summary: '<script>unsafe()</script> Spoken synthetic event.', uncertainty: '' },
      { id: 'three', start_seconds: 7500, end_seconds: 7565.761, thread_id: null, category: 'transition', evidence_type: 'visible', summary: 'Synthetic final interval.', uncertainty: 'No established identity link.' },
      { id: 'four', start_seconds: null, end_seconds: null, thread_id: 'a', category: 'discussion', evidence_type: 'audible', summary: 'An unplaced synthetic statement.', uncertainty: 'No timestamp.' },
    ],
  },
};

function mount() {
  const dom = new JSDOM(html, { url: 'https://example.test/documentary/', pretendToBeVisual: true });
  const { document } = dom.window;
  for (const id of ['zoomableRegion', 'timelineTrack']) {
    document.getElementById(id).getBoundingClientRect = () => ({ left: 0, top: 0, width: 720, height: 300, right: 720, bottom: 300 });
  }
  const seeks = [];
  const selected = [];
  const timeline = createDocumentaryTimeline({ data: fixture, document, onSeek: seconds => seeks.push(seconds), onSelect: event => selected.push(event) });
  return { dom, document, timeline, seeks, selected };
}

test('long source times retain hours and fractional offsets', () => {
  assert.equal(clock(7565.761), '02:06:05.76');
  assert.equal(clock(3601.5), '01:00:01.50');
  assert.equal(clock(3599.999), '01:00:00');
  assert.equal(clock(null), 'Time not established');
  assert.equal(validTime(7565.761, null, 7565.761), true);
  assert.equal(validTime(7566, null, 7565.761), false);
  assert.equal(validTime(30, 20, 7565.761), false);
});

test('model events become sparse intervals without creating a minute activity matrix', () => {
  const events = eventsForViewer(fixture);
  assert.equal(events.timed.length, 3);
  assert.equal(events.unplaced.length, 1);
  assert.equal(events.timed[1].is_point, true);
  assert.equal(events.timed[1].end_utc, null);
  assert.equal(events.timed[2].source, 'Unlinked storyline');
  assert.ok(!Object.hasOwn(events.timed[0], 'bits'));
  const invalid = structuredClone(fixture);
  invalid.analysis.events[0].start_seconds = 8000;
  assert.equal(eventsForViewer(invalid).unplaced.length, 2);
});

test('actual upstream lane and list functions render every timed event with hour labels', () => {
  const { dom, document, timeline } = mount();
  assert.equal(document.querySelectorAll('.manual-event-block').length, 3);
  assert.equal(document.querySelectorAll('#manualEventsTableBody tr').length, 3);
  assert.ok(document.getElementById('manualEventsTableBody').textContent.includes('01:00:01.50'));
  assert.equal(document.getElementById('viewEnd').textContent, '02:06:05.76');
  assert.equal(document.getElementById('unplacedPanel').hidden, false);
  assert.ok(document.getElementById('unplacedEvents').textContent.includes('unplaced synthetic'));
  timeline.setPosition(7565.761);
  assert.equal(document.getElementById('positionMarker').style.left, '100%');
  assert.equal(Number(document.getElementById('sourceSeek').value), 7565.761);
  dom.window.close();
});

test('reused storyline filters combine with category/search and expose no-match state', () => {
  const { dom, document, timeline } = mount();
  timeline.applyFilters({ category: 'discussion', search: 'SpOkEn' });
  assert.equal(document.querySelectorAll('#manualEventsTableBody tr').length, 1);
  const boxes = document.querySelectorAll('#manualEventsSourceFilters input');
  boxes[1].checked = false;
  boxes[1].dispatchEvent(new dom.window.Event('change'));
  assert.equal(document.querySelectorAll('#manualEventsTableBody tr').length, 0);
  assert.equal(document.getElementById('noMatches').hidden, false);
  boxes[1].checked = true;
  boxes[1].dispatchEvent(new dom.window.Event('change'));
  assert.equal(document.getElementById('noMatches').hidden, true);
  timeline.applyFilters({ search: 'unplaced' });
  assert.equal(document.getElementById('unplacedPanel').hidden, false);
  dom.window.close();
});

test('lane and table keyboard interactions seek the same actual source interval', () => {
  const { dom, document, seeks, selected } = mount();
  const point = document.querySelector('.manual-event-block.point');
  assert.equal(point.getAttribute('role'), 'button');
  point.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  assert.equal(seeks.at(-1), 3601.5);
  assert.equal(selected.at(-1).id, 'two');
  const lastRow = document.querySelector('#manualEventsTableBody tr:last-child');
  lastRow.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: ' ', bubbles: true }));
  assert.equal(seeks.at(-1), 7500);
  const range = document.getElementById('sourceSeek');
  range.value = '7565.761';
  range.dispatchEvent(new dom.window.Event('input'));
  assert.equal(seeks.at(-1), 7565.761);
  dom.window.close();
});

test('untrusted model labels and tooltips remain inert text', () => {
  const { dom, document } = mount();
  const point = document.querySelector('.manual-event-block.point');
  point.dispatchEvent(new dom.window.MouseEvent('mouseenter', { clientX: 100, clientY: 100 }));
  assert.ok(document.querySelector('.manual-event-tooltip').textContent.includes('<img'));
  assert.ok(document.querySelector('.manual-event-tooltip').textContent.includes('<script>'));
  assert.equal(document.querySelectorAll('img:not(.brand img), #manualEventsTableBody script, .manual-event-tooltip script').length, 0);
  assert.equal(dom.window.pwned, undefined);
  dom.window.close();
});

test('original zoom handlers retain full source bounds and keyboard zoom can reset', async () => {
  const { dom, document, timeline } = mount();
  const full = timeline.getViewBounds().fullSpan;
  assert.equal(full, 7565761);
  document.getElementById('zoomableRegion').dispatchEvent(new dom.window.WheelEvent('wheel', { clientX: 360, deltaY: -1, cancelable: true }));
  assert.ok(timeline.getViewBounds().viewSpan < full);
  await new Promise(resolve => dom.window.requestAnimationFrame(resolve));
  document.getElementById('zoomResetBtn').click();
  assert.equal(timeline.getViewBounds().viewSpan, full);
  document.getElementById('zoomIn').click();
  assert.equal(document.getElementById('zoomResetBtn').disabled, false);
  assert.ok(!document.getElementById('zoomLabel').textContent.includes('2000'));
  dom.window.close();
});

test('extracted source hashes and the single safe-text adaptation match provenance', () => {
  const source = readFileSync(new URL('../vendor/tracer-viewer/index.html', import.meta.url), 'utf8');
  const published = readFileSync(new URL('../web/documentary/events.mjs', import.meta.url), 'utf8');
  const provenance = JSON.parse(readFileSync(new URL('../web/documentary/provenance.json', import.meta.url)));
  const hash = text => createHash('sha256').update(text).digest('hex');
  assert.equal(hash(source), provenance.template_sha256);
  const lines = source.split('\n');
  for (const [name, region] of Object.entries(provenance.excerpts)) {
    const original = lines.slice(region.start_line - 1, region.end_line).join('\n') + '\n';
    const body = published.split(`// BEGIN upstream:${name}\n`, 2)[1].split(`// END upstream:${name}`, 1)[0];
    assert.equal(hash(original), region.source_sha256);
    assert.equal(hash(body), region.published_sha256);
    let reverted = body;
    for (const adaptation of region.adaptations) reverted = reverted.replace(adaptation.replacement, adaptation.original);
    assert.equal(reverted, original);
    assert.equal(region.adaptations.length, name === 'event_list' ? 1 : 0);
  }
});
