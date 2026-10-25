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

/* @UPSTREAM */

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
