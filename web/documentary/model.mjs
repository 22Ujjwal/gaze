export const CATEGORIES = ['presentation', 'assessment', 'test', 'treatment', 'procedure', 'handoff', 'discussion', 'reported_outcome', 'transition'];

/** Always render hours: long documentary timestamps must not become 126:06. */
export function clock(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Time not established';
  const cents = Math.round(seconds * 100);
  const hours = Math.floor(cents / 360000);
  const minutes = Math.floor(cents / 6000) % 60;
  const remainder = cents % 6000;
  const sec = remainder % 100 ? (remainder / 100).toFixed(2).padStart(5, '0') : String(remainder / 100).padStart(2, '0');
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${sec}`;
}

export function validTime(start, end, duration) {
  return typeof start === 'number' && Number.isFinite(start) && start >= 0 && start <= duration
    && (end === null || end === undefined || (typeof end === 'number' && Number.isFinite(end) && end >= start && end <= duration));
}

export function threadLabel(thread) {
  return typeof thread?.label === 'string' && thread.label.trim() ? thread.label : 'Unlinked storyline';
}

export function eventsForViewer(envelope) {
  const duration = envelope.source.duration_seconds;
  const threads = new Map((envelope.analysis.patient_threads || []).map(thread => [thread.id, thread]));
  const labels = new Map([...threads].map(([id, thread], index) => [id, `Case ${index + 1}: ${threadLabel(thread)}`]));
  const anchor = Date.UTC(2000, 0, 1); // Internal positioning only, never displayed as a clinical date.
  const events = (envelope.analysis.events || []).map((event, idx) => {
    const linked = threads.get(event.thread_id);
    const source = linked ? labels.get(linked.id) : 'Unlinked storyline';
    const summary = typeof event.summary === 'string' ? event.summary : '';
    const uncertainty = typeof event.uncertainty === 'string' ? event.uncertainty.trim() : '';
    const positioned = validTime(event.start_seconds, event.end_seconds, duration);
    return {
      idx, source, event, positioned,
      start_utc: positioned ? new Date(anchor + event.start_seconds * 1000).toISOString() : null,
      end_utc: positioned && event.end_seconds != null ? new Date(anchor + event.end_seconds * 1000).toISOString() : null,
      is_point: event.end_seconds == null || event.end_seconds === event.start_seconds,
      text: uncertainty ? `${summary} Uncertainty: ${uncertainty}` : summary,
      search_text: [source, linked?.id, summary, uncertainty, event.category, event.evidence_type].filter(Boolean).join(' ').toLowerCase(),
    };
  });
  return {
    timed: events.filter(event => event.positioned).sort((a, b) => a.event.start_seconds - b.event.start_seconds || a.idx - b.idx),
    unplaced: events.filter(event => !event.positioned),
  };
}

export function matches(event, { category = '', search = '' } = {}) {
  return (!category || event.event.category === category) && (!search.trim() || event.search_text.includes(search.trim().toLowerCase()));
}
