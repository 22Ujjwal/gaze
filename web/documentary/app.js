import { renderAnalysis, counter } from '../assets/state.mjs';
import { createDocumentaryTimeline } from './events.mjs';
import { clock, validTime, CATEGORIES, threadLabel } from './model.mjs';

const hms = seconds => {
  const s = Math.max(0, Math.floor(seconds));
  return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map(n => String(n).padStart(2, '0')).join(':');
};

const el = id => document.getElementById(id);
let data;
let timeline;
let player;
let ready = false;

function sourceUrl(seconds = 0) {
  const url = new URL(`https://www.youtube-nocookie.com/embed/${data.source.youtube_id}`);
  url.searchParams.set('rel', '0');
  url.searchParams.set('enablejsapi', '1');
  url.searchParams.set('origin', location.origin);
  if (seconds > 0) url.searchParams.set('start', Math.floor(seconds));
  return url.href;
}

function setPosition(seconds) {
  if (!Number.isFinite(seconds)) return;
  const position = Math.max(0, Math.min(data.source.duration_seconds, seconds));
  timeline.setPosition(position);
  el('sourcePosition').value = hms(position);
  el('seekFill').style.width = `${(position / data.source.duration_seconds) * 100}%`;
  const chapter = chapterAt(position);
  const range = el('sourceSeek');
  range.setAttribute('aria-valuetext', `${hms(position)}${chapter ? `, ${chapter.title}` : ''}`);
  el('seekNow').textContent = chapter ? chapter.title : 'Full recording';
  el('sourceLink').href = `https://www.youtube.com/watch?v=${data.source.youtube_id}&t=${Math.floor(position)}s`;
}

function seek(seconds) {
  if (!validTime(seconds, null, data.source.duration_seconds)) return;
  setPosition(seconds);
  const frame = el('sourcePlayer').getBoundingClientRect();
  if (frame.top < 0 || frame.bottom > window.innerHeight) el('workspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
  if (ready) {
    player.seekTo(seconds, true);
    player.playVideo();
  } else {
    el('sourcePlayer').src = sourceUrl(seconds);
  }
}

function chapterAt(seconds) {
  const chapters = data.analysis.chapters || [];
  return chapters.find(chapter => seconds >= chapter.start_seconds && seconds < chapter.end_seconds) || chapters[chapters.length - 1];
}

function buildSeekbar() {
  const duration = data.source.duration_seconds;
  const wrap = el('seekWrap');
  el('seekChapters').replaceChildren(...(data.analysis.chapters || []).map(chapter => {
    const part = document.createElement('i');
    const end = Math.min(chapter.end_seconds, duration);
    part.style.flexGrow = String(Math.max(0, end - chapter.start_seconds));
    return part;
  }));
  const bins = new Array(120).fill(0);
  for (const event of data.analysis.events) {
    if (!Number.isFinite(event.start_seconds)) continue;
    const end = Number.isFinite(event.end_seconds) ? event.end_seconds : event.start_seconds;
    const from = Math.floor((event.start_seconds / duration) * 120);
    const to = Math.floor((end / duration) * 120);
    for (let bin = Math.max(0, from); bin <= Math.min(119, to); bin += 1) bins[bin] += 1;
  }
  const peak = Math.max(1, ...bins);
  el('seekDensity').replaceChildren(...bins.map(count => {
    const tick = document.createElement('i');
    tick.style.height = `${Math.round((count / peak) * 100)}%`;
    return tick;
  }));
  const bubble = el('seekBubble');
  const track = wrap.querySelector('.seek-track');
  track.addEventListener('pointermove', pointer => {
    const box = track.getBoundingClientRect();
    const fraction = Math.max(0, Math.min(1, (pointer.clientX - box.left) / box.width));
    const chapter = chapterAt(fraction * duration);
    bubble.hidden = false;
    bubble.style.left = `${fraction * 100}%`;
    bubble.textContent = `${hms(fraction * duration)}${chapter ? ` · ${chapter.title}` : ''}`;
  });
  track.addEventListener('pointerleave', () => { bubble.hidden = true; });
  el('sourceSeek').addEventListener('keydown', key => {
    const step = key.shiftKey ? 60 : 10;
    const delta = key.key === 'ArrowRight' ? step : key.key === 'ArrowLeft' ? -step : 0;
    if (!delta) return;
    key.preventDefault();
    seek(Math.max(0, Math.min(duration, Number(el('sourceSeek').value) + delta)));
  });
}

let nowId = null;
function eventAt(seconds) {
  let found = null;
  for (const event of data.analysis.events) {
    if (!Number.isFinite(event.start_seconds) || event.start_seconds > seconds) continue;
    const end = Number.isFinite(event.end_seconds) ? event.end_seconds : event.start_seconds + 20;
    if (seconds <= end && (!found || event.start_seconds >= found.start_seconds)) found = event;
  }
  return found;
}

// Keeps the evidence card in step with playback so the page reads as alive without clicks.
function updateNow(seconds) {
  const event = eventAt(seconds);
  if (!event || event.id === nowId) return;
  nowId = event.id;
  selectEvent(event);
  const index = (data.analysis.patient_threads || []).findIndex(thread => thread.id === event.thread_id);
  el('selectionLabel').textContent = `NOW PLAYING · ${index >= 0 ? `CASE ${index + 1}` : 'UNLINKED'}`;
}

// Lane labels read "Case 1"; the full storyline name expands on hover. Re-runs after each upstream re-render.
function decorateLanes() {
  const stack = el('manualEventsStack');
  const playhead = el('lanePlayhead');
  playhead.style.height = `${stack.offsetHeight}px`;
  for (const label of stack.querySelectorAll('.manual-event-lane-label:not([data-short])')) {
    const full = label.textContent;
    const at = full.indexOf(':');
    label.dataset.short = '1';
    label.dataset.rest = at > 0 ? full.slice(at + 1).trim() : '';
    label.title = full;
    label.textContent = at > 0 ? full.slice(0, at) : full.replace(' storyline', '');
  }
  // Keep each label in the emptier end of its lane so it never hides a marker.
  for (const lane of stack.querySelectorAll('.manual-event-lane')) {
    const lefts = [...lane.querySelectorAll('.manual-event-block')].map(block => parseFloat(block.style.left));
    const label = lane.querySelector('.manual-event-lane-label');
    label.classList.toggle('at-end', lefts.some(left => left < 10) && !lefts.some(left => left > 88));
  }
}

// Table rows: short "Case N" source label, and the uncertainty note set apart from the event text.
function decorateRows() {
  const body = el('manualEventsTableBody');
  for (const row of body.querySelectorAll('tr:not([data-short])')) {
    row.dataset.short = '1';
    const src = row.querySelector('.source-cell');
    if (src) { src.title = src.textContent; src.textContent = src.textContent.split(':')[0]; }
    const text = row.lastElementChild;
    const note = text && text.textContent.indexOf(' Uncertainty:');
    if (note > 0) {
      const full = text.textContent;
      const span = document.createElement('span');
      span.className = 'row-uncertainty';
      span.textContent = full.slice(note + 1);
      text.replaceChildren(document.createTextNode(full.slice(0, note)), span);
    }
  }
}

function buildLanes() {
  const stack = el('manualEventsStack');
  const marker = el('positionMarker');
  const playhead = el('lanePlayhead');
  const sync = () => { playhead.hidden = marker.hidden; playhead.style.left = marker.style.left; };
  new MutationObserver(decorateLanes).observe(stack, { childList: true });
  new MutationObserver(sync).observe(marker, { attributes: true, attributeFilter: ['style', 'hidden'] });
  decorateLanes();
  addEventListener('resize', decorateLanes);
  new MutationObserver(decorateRows).observe(el('manualEventsTableBody'), { childList: true });
  decorateRows();
  sync();
}

function selectEvent(event) {
  el('selectionLabel').textContent = 'MODEL-REPORTED EVENT';
  el('selectionTitle').textContent = `${clock(event.start_seconds)}${event.end_seconds != null ? `–${clock(event.end_seconds)}` : ''}`;
  el('selectionText').textContent = event.summary || '';
  el('selectionEvidence').textContent = [event.category?.replaceAll('_', ' '), event.evidence_type?.replaceAll('_', ' ')].filter(Boolean).join(' · ');
  el('selectionUncertainty').hidden = !event.uncertainty;
  el('selectionUncertainty').textContent = event.uncertainty ? `Uncertainty: ${event.uncertainty}` : '';
}

function list(id, values, fallback) {
  const rows = Array.isArray(values) ? values.filter(value => typeof value === 'string' && value.trim()) : [];
  el(id).replaceChildren(...(rows.length ? rows : [fallback]).map(value => {
    const item = document.createElement('li');
    item.textContent = value;
    return item;
  }));
}

function renderChapters() {
  const structure = data.analysis.recording_structure;
  el('recordingStructure').textContent = typeof structure === 'string' ? structure : Array.isArray(structure) ? structure.filter(value => typeof value === 'string').join(' ') : '';
  el('chapters').replaceChildren(...(data.analysis.chapters || []).map(chapter => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'chapter';
    const time = document.createElement('span');
    time.className = 'chapter-time';
    time.textContent = clock(chapter.start_seconds);
    const title = document.createElement('strong');
    title.textContent = chapter.title || 'Untitled chapter';
    button.append(time, title);
    button.disabled = !validTime(chapter.start_seconds, chapter.end_seconds, data.source.duration_seconds);
    button.addEventListener('click', () => {
      el('selectionLabel').textContent = 'MODEL-REPORTED CHAPTER';
      el('selectionTitle').textContent = chapter.title || 'Chapter';
      el('selectionText').textContent = chapter.summary || '';
      el('selectionEvidence').textContent = `${clock(chapter.start_seconds)}–${clock(chapter.end_seconds)}`;
      el('selectionUncertainty').hidden = true;
      seek(chapter.start_seconds);
    });
    return button;
  }));
}

function renderThreadDetails() {
  el('threadDetails').replaceChildren(...(data.analysis.patient_threads || []).map(thread => {
    const article = document.createElement('article');
    const title = document.createElement('h4');
    title.textContent = threadLabel(thread);
    const summary = document.createElement('p');
    summary.textContent = thread.summary || '';
    const basis = document.createElement('p');
    basis.className = 'section-note';
    basis.textContent = `Continuity basis reported by model: ${thread.continuity_basis || 'Not provided; continuity is not established.'}`;
    article.append(title, summary, basis);
    return article;
  }));
}

function renderRun() {
  const run = data.run || {};
  function fact(label, value) {
    const term = document.createElement('dt');
    const description = document.createElement('dd');
    term.textContent = label;
    description.textContent = value;
    el('runFacts').append(term, description);
  }
  fact('Requested model', run.model_requested || 'Not reported');
  fact('Returned model', run.model_returned || 'Not reported');
  fact('Processing mode', run.processing || 'Not reported');
  fact('Thinking / output cap', `${run.settings?.thinking_level || 'Not reported'} / ${counter(run.settings?.max_output_tokens)}`);
  fact('Source duration', clock(data.source.duration_seconds));
  fact('Source transport', data.source.transport || 'Not reported');
  fact('Processing calls / results', `${counter(run.navigation_calls)} / ${counter(run.navigation_results)}`);
  fact('Provider-reported total tokens', counter(run.usage?.total_tokens));
  for (const [key, label] of [['total_input_tokens', 'Input'], ['total_output_tokens', 'Output'], ['total_thought_tokens', 'Thought'], ['total_tool_use_tokens', 'Tool use'], ['total_cached_tokens', 'Cached']]) {
    if (run.usage && Object.hasOwn(run.usage, key)) fact(`${label} tokens`, counter(run.usage[key]));
  }
  fact('Run created', run.created_at_utc || 'Not reported');
  for (const [index, attempt] of (run.prior_attempts || []).entries()) {
    fact(`Earlier attempt ${index + 1}`, `${attempt.status || 'Unknown status'} · ${counter(attempt.usage?.total_tokens)} reported tokens · ${counter(attempt.navigation_calls)} processing calls`);
  }
  el('processingSteps').replaceChildren(...(run.processing_steps || []).map(step => {
    const item = document.createElement('li');
    item.textContent = typeof step.type === 'string' ? step.type.replaceAll('_', ' ') : 'Unspecified step type';
    return item;
  }));
  el('usageNote').textContent = 'The main total is for this saved index. Earlier attempts are listed separately, including failures with unreported usage; unknown is not zero. Token categories may overlap, and reported totals are not invoice cost. Cleanup outcomes are retained in the downloadable JSON.';
  el('runDetails').hidden = false;
}

// Closed disclosures show their key numbers, read from the saved analysis.
function renderPeeks() {
  const a = data.analysis;
  const run = data.run || {};
  const set = (id, text) => { const node = el(id); if (node) node.textContent = text; };
  set('storylinePeek', `${a.patient_threads.length} storylines · filter by case`);
  set('eventsPeek', `${a.events.length} model-reported events in source-time order`);
  set('threadPeek', `${a.patient_threads.length} storylines, each with a stated continuity basis`);
  set('chaptersPeek', `${a.chapters.length} model-reported chapters over ${hms(Math.round(data.source.duration_seconds))}`);
  set('summaryPeek', `Saved summary · ${(a.unresolved_questions || []).length} unresolved questions · ${(a.limitations || []).length} limits`);
  if (run.usage?.total_tokens) set('runPeek', `${run.model_returned || 'Model'} · ${counter(run.usage.total_tokens)} tokens reported · not invoice cost`);
}

function renderReview() {
  const review = data.content_review;
  if (!review?.findings?.length) return;
  el('reviewTitle').textContent = `Content review · ${review.findings.length} unresolved`;
  const first = String(review.findings[0].note || '');
  el('reviewPeek').textContent = `e.g. ${first.length > 72 ? `${first.slice(0, 72).replace(/\s+\S*$/, '')}…` : first}`;
  el('reviewScope').textContent = review.scope || '';
  el('reviewFindings').replaceChildren(...review.findings.map(finding => {
    const row = document.createElement('li');
    const note = document.createElement('p');
    note.textContent = finding.note;
    row.append(note);
    for (const id of finding.event_ids || []) {
      const event = data.analysis.events.find(item => item.id === id);
      if (!event) continue;
      const button = document.createElement('button');
      button.className = 'timestamp';
      button.type = 'button';
      button.textContent = `${id} · ${clock(event.start_seconds)}`;
      button.addEventListener('click', () => { selectEvent(event); seek(event.start_seconds); });
      row.append(button);
    }
    return row;
  }));
  el('contentReview').hidden = false;
}

function connectPlayer() {
  el('sourcePlayer').src = sourceUrl();
  window.onYouTubeIframeAPIReady = () => {
    player = new window.YT.Player('sourcePlayer', { events: {
      onReady() { ready = true; el('playbackState').textContent = 'Official source · timeline follows playback'; },
      onError() { ready = false; el('playbackState').textContent = 'Playback unavailable here — open source on YouTube'; },
    } });
  };
  const script = document.createElement('script');
  script.src = 'https://www.youtube.com/iframe_api';
  script.onerror = () => { el('playbackState').textContent = 'Automatic playback synchronization unavailable'; };
  document.head.append(script);
  window.setInterval(() => {
    if (ready && player.getPlayerState() === 1) {
      const now = player.getCurrentTime();
      setPosition(now);
      updateNow(now);
    }
  }, 500);
}

async function init() {
  try {
    const response = await fetch('./analysis.json');
    if (!response.ok) throw new Error('Saved documentary analysis unavailable');
    data = await response.json();
    if (data.kind !== 'saved_agentic_documentary' || data.source?.youtube_id !== 'Uc-VmUuK-No' || !Number.isFinite(data.source.duration_seconds) || data.source.duration_seconds <= 0 || !Array.isArray(data.analysis?.events)) throw new Error('Unsupported evidence envelope');
    el('workspace').hidden = false;
    el('sourceTitle').textContent = data.source.title || 'Emergency documentary';
    el('indexCounts').textContent = `${data.analysis.patient_threads.length} case stories · ${data.analysis.events.length} events · ${data.analysis.chapters.length} chapters`;
    el('workspaceTitle').textContent = data.source.title || 'Emergency documentary';
    el('duration').textContent = `${clock(data.source.duration_seconds)} · saved whole-video analysis`;
    el('sourceEnd').textContent = hms(data.source.duration_seconds);
    timeline = createDocumentaryTimeline({ data, onSelect: selectEvent, onSeek: seek });
    for (const category of CATEGORIES) {
      const option = document.createElement('option');
      option.value = category;
      option.textContent = category.replaceAll('_', ' ');
      el('eventCategory').append(option);
    }
    const apply = () => timeline.applyFilters({ category: el('eventCategory').value, search: el('eventSearch').value });
    el('eventCategory').addEventListener('change', apply);
    el('eventSearch').addEventListener('input', apply);
    buildSeekbar();
    buildLanes();
    el('sourceSeek').addEventListener('input', () => updateNow(Number(el('sourceSeek').value)));
    renderChapters();
    renderThreadDetails();
    renderAnalysis(el('summary'), data.analysis.summary || '', { durationSeconds: data.source.duration_seconds, onTimestamp: seek });
    list('unresolved', data.analysis.unresolved_questions, 'No additional unresolved questions were listed in this output.');
    list('limitations', data.analysis.limitations, 'No additional limitations were listed in this output. This does not establish accuracy or exhaustive coverage.');
    renderRun();
    renderPeeks();
    renderReview();
    setPosition(0);
    connectPlayer();
  } catch (error) {
    el('loadError').hidden = false;
    el('workspace').hidden = true;
    console.error('Documentary evidence could not be loaded:', error);
  }
}
init();
