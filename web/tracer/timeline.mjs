// Generated output: scripts/export_tracer_demo.py inserts pinned TRACER functions
// below, with the documented label-font correction. The adapter connects saved
// data and source-time playback; upstream timeline logic remains in place.
import { binAt, elapsed } from './source-time.mjs';

export function createTracerTimeline({ data, onSeek, document = globalThis.document }) {
  const window = document.defaultView;
  const requestAnimationFrame = window.requestAnimationFrame.bind(window);
  const timelineBounds = data.timeline_bounds;
  const activityHeatmap = data.bins.map(bin => ({ utc: bin.index_utc, bits: bin.bits }));
  const activityLabels = data.activity_labels;
  const videoFiles = data.bins.map(bin => bin.id);
  const minuteCaptions = Object.fromEntries(data.bins.map(bin => [bin.id, bin.caption]));
  const anchor = new Date(timelineBounds.start_utc).getTime();
  const patientReports = [{
    filename: data.report.id,
    hour_start_utc: new Date(anchor + data.report.start_seconds * 1000).toISOString(),
    hour_end_utc: new Date(anchor + data.report.end_seconds * 1000).toISOString(),
  }];
  let currentVideoIndex = 0;
  let currentVideoPath = videoFiles[0];
  let viewStartMs = null;
  let viewEndMs = null;
  let selectedSeconds = 0;
  const MIN_VIEW_SPAN_MS = Math.min(60000, data.source.duration_seconds * 1000);

// BEGIN upstream:taxonomy_and_legend
        const ACTION_GROUPS = [
            { name: 'Interaction', color: '#472b6a', labels: ['clinician_patient_contact', 'patient_communication',
                                                              'clinician_patient_object_exchange', 'patient_restrained'] },
            { name: 'Head',        color: '#6e1c00', labels: ['patient_looking_at_others', 'patient_head_turning'] },
            { name: 'Torso',       color: '#ac2d51', labels: ['patient_position_change', 'patient_other_torso_movement'] },
            { name: 'Arms',        color: '#3d3b00', labels: ['patient_grabbing_medical_equipment', 'patient_using_non_medical_objects',
                                                              'patient_gesticulating', 'patient_adjusting_bedding', 'patient_other_arm_movements'] },
            { name: 'Legs',        color: '#006b6e', labels: ['patient_leg_in_bed_movement', 'patient_leg_ADL_movement'] },
        ];
        const ACTION_SHORT_NAMES = {
            clinician_patient_contact: 'clinician contact', patient_communication: 'talking',
            clinician_patient_object_exchange: 'object exchange', patient_restrained: 'restrained',
            patient_looking_at_others: 'looking at others', patient_head_turning: 'head turning',
            patient_position_change: 'changing bed position', patient_other_torso_movement: 'torso movements',
            patient_grabbing_medical_equipment: 'grabbing medical equipment', patient_using_non_medical_objects: 'using objects',
            patient_gesticulating: 'gesticulating', patient_adjusting_bedding: 'adjusting bedding',
            patient_other_arm_movements: 'other arm motions', patient_leg_in_bed_movement: 'leg movements in bed',
            patient_leg_ADL_movement: 'leg movements out of bed',
        };
        // Display rows for the current label set: [{idx, label, group, color, first}] in figure order,
        // with any label the groups do not name appended in grey.
        function heatmapRows() {
            const rows = [];
            const seen = new Set();
            for (const g of ACTION_GROUPS) {
                let first = true;
                for (const lbl of g.labels) {
                    const idx = activityLabels.indexOf(lbl);
                    if (idx === -1) continue;
                    rows.push({ idx, label: lbl, group: g.name, color: g.color, first });
                    seen.add(lbl); first = false;
                }
            }
            activityLabels.forEach((lbl, idx) => {
                if (!seen.has(lbl)) rows.push({ idx, label: lbl, group: 'Other', color: '#555555', first: rows.length === 0 || rows[rows.length - 1].group !== 'Other' });
            });
            return rows;
        }
        function renderHeatmapLegend() {
            const el = document.getElementById('heatmapLegend');
            if (!el) return;
            el.innerHTML = ACTION_GROUPS.map(g =>
                `<span class="hm-legend-item"><span class="hm-legend-swatch" style="background:${g.color}"></span>${g.name}</span>`).join('');
        }
// END upstream:taxonomy_and_legend

// BEGIN upstream:caption
        function updateMinuteCaption() {
            const box = document.getElementById('minuteCaption');
            const textEl = document.getElementById('minuteCaptionText');
            if (!box || !textEl) return;
            const baseEntry = videoFiles[currentVideoIndex] || '';
            let summary = minuteCaptions[currentVideoPath] || minuteCaptions[baseEntry];
            if (!summary && currentVideoPath) {
                const alt = currentVideoPath.endsWith('_rt.mp4')
                    ? currentVideoPath.replace('_rt.mp4', '_lt.mp4')
                    : currentVideoPath.endsWith('_lt.mp4')
                        ? currentVideoPath.replace('_lt.mp4', '_rt.mp4')
                        : null;
                if (alt) summary = minuteCaptions[alt];
            }
            if (summary) {
                textEl.textContent = summary;
                box.style.display = 'block';
            } else {
                textEl.textContent = '';
                box.style.display = 'none';
            }
        }

// END upstream:caption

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

// BEGIN upstream:canvas_heatmap
        function renderActivityHeatmap() {
            const canvas = document.getElementById('heatmapCanvas');
            if (!canvas) return;

            const nLabels = activityLabels.length;

            if (!timelineBounds || !activityHeatmap.length || nLabels === 0) {
                const ctx = canvas.getContext('2d');
                canvas.width = canvas.offsetWidth;
                canvas.height = canvas.offsetHeight;
                ctx.clearRect(0, 0, canvas.width, canvas.height);
                return;
            }

            const _vb = getTimelineViewBounds();
            const startTime = _vb.viewStart;
            const endTime = _vb.viewEnd;
            const totalDuration = endTime - startTime;
            if (totalDuration <= 0) return;

            // Set canvas resolution to match displayed size
            const rect = canvas.parentElement.getBoundingClientRect();
            const dpr = window.devicePixelRatio || 1;
            canvas.width = rect.width * dpr;
            canvas.height = rect.height * dpr;
            const ctx = canvas.getContext('2d');
            ctx.scale(dpr, dpr);

            const W = rect.width;
            const H = rect.height;
            const rowH = H / nLabels;
            // Full width used for data — same as the timeline div below
            const minuteW = W / (totalDuration / 60000);

            ctx.clearRect(0, 0, W, H);

            // Draw background
            ctx.fillStyle = '#f0f0f0';
            ctx.fillRect(0, 0, W, H);

            const rows = heatmapRows();

            // Row separators: faint within a group, solid between groups
            for (let i = 1; i < rows.length; i++) {
                const boundary = rows[i].first;
                ctx.strokeStyle = boundary ? 'rgba(0,0,0,0.35)' : 'rgba(0,0,0,0.08)';
                ctx.lineWidth = boundary ? 1 : 0.5;
                ctx.beginPath();
                ctx.moveTo(0, i * rowH);
                ctx.lineTo(W, i * rowH);
                ctx.stroke();
            }

            // Draw heatmap cells in the group colour of each row
            for (const entry of activityHeatmap) {
                const t = new Date(entry.utc).getTime();
                const x = ((t - startTime) / totalDuration) * W;
                if (x < -minuteW || x > W) continue;

                const bits = entry.bits;
                for (let r = 0; r < rows.length; r++) {
                    if (bits[rows[r].idx]) {
                        ctx.fillStyle = rows[r].color;
                        ctx.fillRect(x, r * rowH, Math.max(minuteW, 1), rowH);
                    }
                }
            }

            // Y-axis labels (figure wording, group colour) on a translucent background
            const fontSize = Math.min(11, rowH - 1);
            ctx.font = `${fontSize}px sans-serif`;
            ctx.textBaseline = 'middle';
            for (let r = 0; r < rows.length; r++) {
                const short = ACTION_SHORT_NAMES[rows[r].label] || rows[r].label.replace(/_/g, ' ');
                const textW = ctx.measureText(short).width;
                ctx.fillStyle = 'rgba(255,255,255,0.8)';
                ctx.fillRect(0, r * rowH, textW + 4, rowH);
                ctx.fillStyle = rows[r].color;
                ctx.fillText(short, 2, r * rowH + rowH / 2);
            }
            renderHeatmapLegend();
        }

// END upstream:canvas_heatmap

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

// BEGIN upstream:report_selection
        function findReportForCurrentVideo() {
            const videoTime = getCurrentVideoUTCTime();
            if (!videoTime || !patientReports.length) return null;
            const vt = videoTime.getTime();
            for (const report of patientReports) {
                const start = new Date(report.hour_start_utc).getTime();
                const end = new Date(report.hour_end_utc).getTime();
                if (vt >= start && vt < end) return report;
            }
            return null;
        }

// END upstream:report_selection


  // The upstream report selector consumes indexing time. It never invents a
  // patient date, and its public label is the actual source coverage interval.
  function getCurrentVideoUTCTime() {
    return new Date(anchor + data.bins[currentVideoIndex].start_seconds * 1000);
  }

  function updateZoomIndicator() {
    const bounds = getTimelineViewBounds();
    const start = (bounds.viewStart - anchor) / 1000;
    const end = (bounds.viewEnd - anchor) / 1000;
    document.getElementById('zoomLabel').textContent = bounds.isZoomed
      ? `${(bounds.fullSpan / bounds.viewSpan).toFixed(2)}× · ${elapsed(start)}–${elapsed(end)}`
      : '1.00× · entire recording';
    document.getElementById('zoomResetBtn').disabled = !bounds.isZoomed;
    document.getElementById('startLabel').textContent = elapsed(start);
    document.getElementById('endLabel').textContent = elapsed(end);
  }

  function renderAllTimelineViews() {
    renderActivityHeatmap();
    updateZoomIndicator();
    const bounds = getTimelineViewBounds();
    const fraction = (anchor + selectedSeconds * 1000 - bounds.viewStart) / bounds.viewSpan;
    document.getElementById('timelineProgress').style.width = `${Math.max(0, Math.min(1, fraction)) * 100}%`;
    const marker = document.getElementById('timelineMarker');
    marker.hidden = fraction < 0 || fraction > 1;
    marker.style.left = `${fraction * 100}%`;
  }

  function seekFromPointer(event) {
    const bounds = getTimelineViewBounds();
    const rect = event.currentTarget.getBoundingClientRect();
    if (!rect.width) return;
    const fraction = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    onSeek((bounds.viewStart + fraction * bounds.viewSpan - anchor) / 1000);
  }

  for (const id of ['activityHeatmap', 'timeline']) {
    document.getElementById(id).addEventListener('click', seekFromPointer);
  }

  // Explicit keyboard controls complement the original mouse wheel/drag handlers.
  for (const [id, factor] of [['zoomIn', 1 / 1.2], ['zoomOut', 1.2]]) {
    document.getElementById(id).addEventListener('click', () => {
      const bounds = getTimelineViewBounds();
      const mid = (bounds.viewStart + bounds.viewEnd) / 2;
      const span = bounds.viewSpan * factor;
      if (span >= bounds.fullSpan) return resetTimelineView();
      const clamped = clampViewToBounds(mid - span / 2, mid + span / 2);
      viewStartMs = clamped.vs;
      viewEndMs = clamped.ve;
      renderAllTimelineViews();
    });
  }
  const seekRange = document.getElementById('sourceSeek');
  seekRange.max = data.source.duration_seconds;
  seekRange.addEventListener('input', () => onSeek(Number(seekRange.value)));

  // Use interval membership, not the nearest minute; 00:59 belongs to bin 0.
  const heatmap = document.getElementById('activityHeatmap');
  const hoverText = document.getElementById('heatmapHover');
  heatmap.addEventListener('mousemove', event => {
    const rect = heatmap.getBoundingClientRect();
    const bounds = getTimelineViewBounds();
    if (!rect.width || !rect.height) return;
    const seconds = (bounds.viewStart + (event.clientX - rect.left) / rect.width * bounds.viewSpan - anchor) / 1000;
    const bin = data.bins[binAt(data.bins, seconds)];
    const rows = heatmapRows();
    const row = rows[Math.max(0, Math.min(rows.length - 1, Math.floor((event.clientY - rect.top) / rect.height * rows.length)))];
    if (!bin || !row) return;
    hoverText.textContent = `${elapsed(bin.start_seconds)}–${elapsed(bin.end_seconds)} · ${ACTION_SHORT_NAMES[row.label]}: ${bin.bits[row.idx] ? 'predicted' : 'not labeled active'}`;
  });

  window.addEventListener('resize', scheduleTimelineRender);
  renderAllTimelineViews();

  return {
    setPosition(seconds) {
      selectedSeconds = Math.max(0, Math.min(data.source.duration_seconds, seconds));
      seekRange.value = selectedSeconds;
      currentVideoIndex = binAt(data.bins, selectedSeconds);
      currentVideoPath = videoFiles[currentVideoIndex];
      updateMinuteCaption();
      renderAllTimelineViews();
      return { index: currentVideoIndex, report: findReportForCurrentVideo() };
    },
    getViewBounds: getTimelineViewBounds,
  };
}
