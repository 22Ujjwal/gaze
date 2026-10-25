// Built by build-documentary-viewer.py from pinned TRACER event-lane functions.
// Model-reported events are not manual annotations or a TRACER perception index.
import { clock, eventsForViewer, matches } from './model.mjs';

export function createDocumentaryTimeline({ data, onSelect, onSeek, document = globalThis.document }) {
  const window = document.defaultView;
  const requestAnimationFrame = window.requestAnimationFrame.bind(window);
  const anchor = Date.UTC(2000, 0, 1);
  const timelineBounds = { start_utc: new Date(anchor).toISOString(), end_utc: new Date(anchor + data.source.duration_seconds * 1000).toISOString() };
  const MIN_VIEW_SPAN_MS = Math.min(60000, data.source.duration_seconds * 1000);
  let viewStartMs = null;
  let viewEndMs = null;
  let selectedIdx = null;
  let position = 0;
  let filters = {};
  const all = eventsForViewer(data);
  let manualEventsData = [];
  let manualSources = [];
  const MANUAL_SOURCE_COLORS = ['#4e79a7', '#f28e2b', '#59a14f', '#e15759', '#76b7b2', '#edc948', '#b07aa1', '#ff9da7'];
  const manualSourceColor = Object.create(null);
  const manualSourceVisible = Object.create(null);
  let tooltip = null;

/* @UPSTREAM */

  function _formatManualPT(iso) {
    return iso ? clock((Date.parse(iso) - anchor) / 1000) : '—';
  }

  function jumpToManualEvent(item) {
    selectedIdx = item.idx;
    highlightActiveManualEvent();
    onSelect(item.event);
    onSeek(item.event.start_seconds);
  }

  function highlightActiveManualEvent() {
    for (const node of document.querySelectorAll('.manual-event-block, #manualEventsTableBody tr')) {
      const idx = Number(node.dataset.idx);
      const item = manualEventsData.find(event => event.idx === idx);
      node.classList.toggle('active', idx === selectedIdx);
      if (!item || node.dataset.keyboardReady) continue;
      node.tabIndex = 0;
      if (node.classList.contains('manual-event-block')) node.setAttribute('role', 'button');
      node.setAttribute('aria-label', `${clock(item.event.start_seconds)}: ${item.text}`);
      node.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          jumpToManualEvent(item);
        }
      });
      node.dataset.keyboardReady = 'true';
    }
  }

  function showManualEventTooltip(event, item) {
    if (!tooltip) {
      tooltip = document.createElement('div');
      tooltip.className = 'manual-event-tooltip';
      document.body.append(tooltip);
    }
    tooltip.textContent = `${item.source} · ${_formatManualPT(item.start_utc)}${item.end_utc ? `–${_formatManualPT(item.end_utc)}` : ' (time marker)'}\n${item.text}`;
    tooltip.hidden = false;
    positionManualEventTooltip(event);
  }

  function positionManualEventTooltip(event) {
    if (!tooltip) return;
    const rect = tooltip.getBoundingClientRect();
    tooltip.style.left = `${Math.max(8, Math.min(event.clientX + 12, window.innerWidth - rect.width - 8))}px`;
    tooltip.style.top = `${Math.max(8, Math.min(event.clientY + 12, window.innerHeight - rect.height - 8))}px`;
  }

  function hideManualEventTooltip() { if (tooltip) tooltip.hidden = true; }

  function updateZoomIndicator() {
    const bounds = getTimelineViewBounds();
    const range = `${clock((bounds.viewStart - anchor) / 1000)}–${clock((bounds.viewEnd - anchor) / 1000)}`;
    document.getElementById('zoomLabel').textContent = `${(bounds.fullSpan / bounds.viewSpan).toFixed(2)}× · ${range}`;
    document.getElementById('zoomResetBtn').disabled = !bounds.isZoomed;
    document.getElementById('viewStart').textContent = clock((bounds.viewStart - anchor) / 1000);
    document.getElementById('viewEnd').textContent = clock((bounds.viewEnd - anchor) / 1000);
    const marker = document.getElementById('positionMarker');
    const fraction = (anchor + position * 1000 - bounds.viewStart) / bounds.viewSpan;
    marker.hidden = fraction < 0 || fraction > 1;
    marker.style.left = `${fraction * 100}%`;
  }

  function renderAllTimelineViews() {
    renderManualEventLanes();
    updateZoomIndicator();
  }

  function renderUnplaced() {
    const list = document.getElementById('unplacedEvents');
    const visible = all.unplaced.filter(item => matches(item, filters) && manualSourceVisible[item.source] !== false);
    list.replaceChildren(...visible.map(item => {
      const li = document.createElement('li');
      li.textContent = `${item.source}: ${item.text}`;
      return li;
    }));
    document.getElementById('unplacedPanel').hidden = visible.length === 0;
  }

  function updateManualEventCount() {
    const count = manualEventsData.filter(item => manualSourceVisible[item.source]).length;
    document.getElementById('manualEventsCount').textContent = `${count} shown of ${all.timed.length} timed events`;
    document.getElementById('noMatches').hidden = count !== 0;
    renderUnplaced();
  }

  for (const source of [...new Set([...all.timed, ...all.unplaced].map(item => item.source))]) {
    manualSources.push(source);
    manualSourceVisible[source] = true;
    manualSourceColor[source] = MANUAL_SOURCE_COLORS[(manualSources.length - 1) % MANUAL_SOURCE_COLORS.length];
  }
  renderManualEventSourceFilters();
  const region = document.getElementById('timelineTrack');
  region.addEventListener('click', event => {
    const bounds = getTimelineViewBounds();
    const rect = region.getBoundingClientRect();
    if (!rect.width) return;
    const fraction = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    onSeek((bounds.viewStart + fraction * bounds.viewSpan - anchor) / 1000);
  });
  for (const [id, factor] of [['zoomIn', 1 / 1.2], ['zoomOut', 1.2]]) {
    document.getElementById(id).addEventListener('click', () => {
      const bounds = getTimelineViewBounds();
      const span = bounds.viewSpan * factor;
      if (span >= bounds.fullSpan) return resetTimelineView();
      const mid = (bounds.viewStart + bounds.viewEnd) / 2;
      const clamped = clampViewToBounds(mid - span / 2, mid + span / 2);
      viewStartMs = clamped.vs;
      viewEndMs = clamped.ve;
      renderAllTimelineViews();
    });
  }
  const range = document.getElementById('sourceSeek');
  range.max = data.source.duration_seconds;
  range.addEventListener('input', () => onSeek(Number(range.value)));
  window.addEventListener('resize', scheduleTimelineRender);

  function applyFilters(next = {}) {
    filters = next;
    manualEventsData = all.timed.filter(item => matches(item, filters));
    renderAllTimelineViews();
    renderManualEventList();
    updateManualEventCount();
  }
  applyFilters();
  return {
    applyFilters,
    setPosition(seconds) {
      position = Math.max(0, Math.min(data.source.duration_seconds, seconds));
      range.value = position;
      document.getElementById('sourcePosition').value = clock(position);
      updateZoomIndicator();
    },
    getViewBounds: getTimelineViewBounds,
  };
}
