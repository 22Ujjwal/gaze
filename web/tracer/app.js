import { renderAnalysis } from '../assets/state.mjs';
import { elapsed } from './source-time.mjs';

const byId = id => document.getElementById(id);
let data = null;
let player = null;

function eventAt(seconds) {
  const position = Math.max(0, Math.min(data.source.duration_seconds, seconds));
  const containing = data.events.findIndex(event => position >= event.start_seconds && position < event.end_seconds);
  if (containing !== -1) return containing;
  let nearest = 0;
  for (const [index, event] of data.events.entries()) {
    if (event.start_seconds <= position) nearest = index;
  }
  return nearest;
}

function showPosition(seconds) {
  if (!data) return;
  const position = Math.max(0, Math.min(data.source.duration_seconds, Number(seconds) || 0));
  const index = eventAt(position);
  const event = data.events[index];
  byId('sourceSeek').value = String(position);
  byId('selectedTime').value = elapsed(position);
  byId('timelineProgress').style.width = `${position / data.source.duration_seconds * 100}%`;
  byId('timelineMarker').style.left = `${position / data.source.duration_seconds * 100}%`;
  byId('selectedRange').textContent = `${elapsed(event.start_seconds)}–${elapsed(event.end_seconds)}`;
  byId('captionHeading').textContent = event.title;
  byId('minuteCaptionText').textContent = event.summary;
  byId('selectedActions').replaceChildren(...event.tags.map(label => {
    const tag = document.createElement('span');
    tag.className = 'pill';
    tag.textContent = label;
    return tag;
  }));
  for (const [buttonIndex, button] of [...byId('eventButtons').children].entries()) {
    button.setAttribute('aria-pressed', String(buttonIndex === index));
  }
}

function seek(seconds, play = false) {
  showPosition(seconds);
  if (!player) return;
  player.currentTime = Math.min(Number(seconds) || 0, data.source.duration_seconds);
  if (play) player.play().catch(() => {});
}

function renderEvents() {
  byId('eventButtons').replaceChildren(...data.events.map((event, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(index === 0));
    const time = document.createElement('span');
    time.textContent = elapsed(event.start_seconds);
    const title = document.createElement('strong');
    title.textContent = event.short_title;
    button.append(time, title);
    button.addEventListener('click', () => seek(event.start_seconds, true));
    return button;
  }));
}

function hydratePage() {
  const duration = elapsed(data.source.duration_seconds);
  byId('recordingTitle').textContent = data.source.title;
  byId('recordingMeta').textContent = `Fictional footage · ${duration}`;
  byId('timelineTitle').textContent = data.source.title;
  byId('coverage').textContent = `00:00–${duration}`;
  byId('endLabel').textContent = duration;
  byId('sourceSeek').max = String(data.source.duration_seconds);
  byId('reportCoverage').textContent = `00:00–${duration}`;
  byId('sourceHash').textContent = data.source.sha256;
  byId('modelName').textContent = data.model;
  byId('tokenCount').textContent = data.run.total_tokens.toLocaleString();
  byId('tracerRunPeek').textContent = `${data.model} · ${data.run.total_tokens.toLocaleString()} tokens reported · one saved whole-video request`;
  if (['127.0.0.1', 'localhost'].includes(window.location.hostname)) {
    player = byId('sourcePlayer');
    player.src = './source.mp4';
    byId('localVideoFrame').hidden = false;
    byId('protectedSource').hidden = true;
    byId('playbackState').textContent = 'Local source · playback follows timeline';
    player.addEventListener('timeupdate', () => showPosition(player.currentTime));
  }
  renderEvents();
  renderAnalysis(byId('reportBody'), data.report.markdown, {
    durationSeconds: data.source.duration_seconds,
    onTimestamp: seconds => seek(seconds, true),
  });
  showPosition(0);
}

async function init() {
  try {
    const response = await fetch('./whole-video.json');
    if (!response.ok) throw new Error('Saved recording unavailable');
    data = await response.json();
    if (data.kind !== 'saved_whole_video_analysis' || !Array.isArray(data.events) || !data.events.length) {
      throw new Error('Unexpected public fixture');
    }
    hydratePage();
    byId('sourceSeek').addEventListener('input', event => seek(event.target.value));
    byId('timeline').addEventListener('click', event => {
      const rect = event.currentTarget.getBoundingClientRect();
      seek((event.clientX - rect.left) / rect.width * data.source.duration_seconds);
    });
  } catch (error) {
    byId('loadError').hidden = false;
    byId('minuteCaptionText').textContent = 'Saved observations could not be loaded.';
    console.error('Saved recording initialization failed:', error);
  }
}

init();
