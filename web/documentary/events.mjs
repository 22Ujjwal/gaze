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

// BEGIN upstream:source_filters
        function renderManualEventSourceFilters() {
            const container = document.getElementById('manualEventsSourceFilters');
            if (!container) return;
            container.innerHTML = '';
            for (const src of manualSources) {
                const label = document.createElement('label');
                label.className = 'manual-events-source-filter';
                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.checked = manualSourceVisible[src];
                cb.onchange = () => {
                    manualSourceVisible[src] = cb.checked;
                    renderManualEventLanes();
                    renderManualEventList();
                    updateManualEventCount();
                };
                const swatch = document.createElement('span');
                swatch.className = 'manual-events-source-swatch';
                swatch.style.backgroundColor = manualSourceColor[src];
                const text = document.createElement('span');
                text.textContent = src;
                label.appendChild(cb);
                label.appendChild(swatch);
                label.appendChild(text);
                container.appendChild(label);
            }
        }

// END upstream:source_filters

// BEGIN upstream:event_lanes
        function renderManualEventLanes() {
            const stack = document.getElementById('manualEventsStack');
            if (!stack) return;
            stack.innerHTML = '';
            if (!manualEventsData.length || !timelineBounds) return;
            const vb = getTimelineViewBounds();
            if (!vb || vb.viewSpan <= 0) return;

            for (const src of manualSources) {
                if (!manualSourceVisible[src]) continue;
                const lane = document.createElement('div');
                lane.className = 'manual-event-lane';
                const label = document.createElement('div');
                label.className = 'manual-event-lane-label';
                label.textContent = src;
                lane.appendChild(label);
                const track = document.createElement('div');
                track.className = 'manual-event-lane-track';
                lane.appendChild(track);

                const srcEvents = manualEventsData.filter(e => e.source === src);
                for (const e of srcEvents) {
                    const startMs = new Date(e.start_utc).getTime();
                    const endMs = e.end_utc ? new Date(e.end_utc).getTime() : startMs;
                    if (endMs < vb.viewStart || startMs > vb.viewEnd) continue;
                    const block = document.createElement('div');
                    block.className = 'manual-event-block' + (e.is_point ? ' point' : '');
                    block.dataset.idx = e.idx;
                    const leftPct = ((startMs - vb.viewStart) / vb.viewSpan) * 100;
                    let widthPct;
                    if (e.is_point) {
                        widthPct = 0.4;
                    } else {
                        widthPct = ((endMs - startMs) / vb.viewSpan) * 100;
                        if (widthPct < 0.4) widthPct = 0.4;
                    }
                    block.style.left = leftPct + '%';
                    block.style.width = widthPct + '%';
                    block.style.backgroundColor = manualSourceColor[src];
                    block.addEventListener('mouseenter', (ev) => showManualEventTooltip(ev, e));
                    block.addEventListener('mousemove', (ev) => positionManualEventTooltip(ev));
                    block.addEventListener('mouseleave', hideManualEventTooltip);
                    block.addEventListener('click', (ev) => {
                        ev.stopPropagation();
                        jumpToManualEvent(e);
                    });
                    track.appendChild(block);
                }
                stack.appendChild(lane);
            }
            highlightActiveManualEvent();
        }

// END upstream:event_lanes

// BEGIN upstream:event_list
        function renderManualEventList() {
            const tbody = document.getElementById('manualEventsTableBody');
            if (!tbody) return;
            tbody.innerHTML = '';
            const visible = manualEventsData.filter(e => manualSourceVisible[e.source]);
            for (const e of visible) {
                const tr = document.createElement('tr');
                tr.dataset.idx = e.idx;
                tr.onclick = () => jumpToManualEvent(e);
                const tdSrc = document.createElement('td');
                tdSrc.className = 'source-cell';
                // Short label ("Case 1"); the full storyline name stays on hover and in the timeline lanes.
                tdSrc.textContent = String(e.source).split(':')[0];
                tdSrc.title = e.source;
                const tdStart = document.createElement('td');
                tdStart.className = 'time-cell';
                tdStart.textContent = _formatManualPT(e.start_utc);
                const tdEnd = document.createElement('td');
                tdEnd.className = 'time-cell';
                tdEnd.textContent = e.end_utc ? _formatManualPT(e.end_utc) : '—';
                const tdText = document.createElement('td');
                const at = String(e.text).indexOf(' Uncertainty:');
                if (at > 0) {
                    tdText.append(document.createTextNode(e.text.slice(0, at)));
                    const unc = document.createElement('span');
                    unc.className = 'row-uncertainty';
                    unc.textContent = e.text.slice(at + 1);
                    tdText.appendChild(unc);
                } else {
                    tdText.textContent = e.text;
                }
                tr.appendChild(tdSrc);
                tr.appendChild(tdStart);
                tr.appendChild(tdEnd);
                tr.appendChild(tdText);
                tbody.appendChild(tr);
            }
            highlightActiveManualEvent();
        }

// END upstream:event_list

// BEGIN upstream:view_window
        function getTimelineViewBounds() {
            if (!timelineBounds) return null;
            const fullStart = new Date(timelineBounds.start_utc).getTime();
            const fullEnd = new Date(timelineBounds.end_utc).getTime();
            const vs = (viewStartMs != null) ? viewStartMs : fullStart;
            const ve = (viewEndMs != null) ? viewEndMs : fullEnd;
            return {
                viewStart: vs,
                viewEnd: ve,
                viewSpan: ve - vs,
                fullStart,
                fullEnd,
                fullSpan: fullEnd - fullStart,
                isZoomed: (viewStartMs != null || viewEndMs != null),
            };
        }
        function resetTimelineView() {
            viewStartMs = null;
            viewEndMs = null;
            renderAllTimelineViews();
        }
        function clampViewToBounds(vs, ve) {
            const fullStart = new Date(timelineBounds.start_utc).getTime();
            const fullEnd = new Date(timelineBounds.end_utc).getTime();
            const fullSpan = fullEnd - fullStart;
            let span = Math.max(MIN_VIEW_SPAN_MS, Math.min(fullSpan, ve - vs));
            if (vs < fullStart) vs = fullStart;
            if (vs + span > fullEnd) vs = fullEnd - span;
            return { vs, ve: vs + span };
        }

// END upstream:view_window

// BEGIN upstream:render_scheduler
        let _timelineRenderPending = false;
        function scheduleTimelineRender() {
            if (_timelineRenderPending) return;
            _timelineRenderPending = true;
            requestAnimationFrame(() => {
                _timelineRenderPending = false;
                renderAllTimelineViews();
            });
        }

// END upstream:render_scheduler

// BEGIN upstream:zoom_and_pan
        (function setupZoomAndPan() {
            const region = document.getElementById('zoomableRegion');
            const resetBtn = document.getElementById('zoomResetBtn');
            if (!region || !resetBtn) return;

            resetBtn.addEventListener('click', function(e) {
                e.stopPropagation();
                resetTimelineView();
            });

            // Wheel to zoom (cursor-anchored)
            region.addEventListener('wheel', function(e) {
                if (!timelineBounds) return;
                // Ignore wheel inside the settings popup (let it scroll)
                if (e.target.closest('.chart-settings-popup')) return;
                e.preventDefault();
                const vb = getTimelineViewBounds();
                const rect = region.getBoundingClientRect();
                const xPct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
                const cursorTimeMs = vb.viewStart + xPct * vb.viewSpan;
                const factor = (e.deltaY < 0) ? (1 / 1.2) : 1.2;
                let newSpan = vb.viewSpan * factor;
                newSpan = Math.max(MIN_VIEW_SPAN_MS, Math.min(vb.fullSpan, newSpan));
                let newStart = cursorTimeMs - xPct * newSpan;
                let newEnd = newStart + newSpan;
                const clamped = clampViewToBounds(newStart, newEnd);
                if (newSpan >= vb.fullSpan) {
                    viewStartMs = null;
                    viewEndMs = null;
                } else {
                    viewStartMs = clamped.vs;
                    viewEndMs = clamped.ve;
                }
                scheduleTimelineRender();
            }, { passive: false });

            // Drag to pan (with click-preservation threshold)
            let _pan = null;
            region.addEventListener('mousedown', function(e) {
                if (!timelineBounds) return;
                if (e.button !== 0) return;
                if (e.target.closest(
                    '.med-bar, .med-lane, .rass-marker, ' +
                    '.chart-settings-btn, .chart-settings-popup, ' +
                    'input, button, select, textarea, a'
                )) return;
                const rect = region.getBoundingClientRect();
                const vb = getTimelineViewBounds();
                _pan = {
                    clientX: e.clientX,
                    startViewStart: vb.viewStart,
                    startViewEnd: vb.viewEnd,
                    rectWidth: rect.width,
                    moved: false,
                };
            });
            document.addEventListener('mousemove', function(e) {
                if (!_pan) return;
                const dx = e.clientX - _pan.clientX;
                if (!_pan.moved) {
                    if (Math.abs(dx) < 4) return;
                    _pan.moved = true;
                    region.classList.add('panning');
                }
                const span = _pan.startViewEnd - _pan.startViewStart;
                const dMs = -(dx / _pan.rectWidth) * span;
                let newStart = _pan.startViewStart + dMs;
                let newEnd = newStart + span;
                const clamped = clampViewToBounds(newStart, newEnd);
                viewStartMs = clamped.vs;
                viewEndMs = clamped.ve;
                scheduleTimelineRender();
            });
            document.addEventListener('mouseup', function(e) {
                if (!_pan) return;
                const moved = _pan.moved;
                region.classList.remove('panning');
                _pan = null;
                if (moved) {
                    // Swallow the click that fires after drag so it doesn't seek
                    const capture = (ev) => {
                        ev.stopPropagation();
                        ev.preventDefault();
                        document.removeEventListener('click', capture, true);
                    };
                    document.addEventListener('click', capture, true);
                }
            });

        })();

// END upstream:zoom_and_pan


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
