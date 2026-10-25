import { renderAnalysis } from '../assets/state.mjs';
import { createTracerTimeline } from './timeline.mjs';
import { elapsed } from './source-time.mjs';

const byId = id => document.getElementById(id);
let player = null;
let playerReady = false;
let timeline = null;
let data = null;

function embedUrl(seconds = 0) {
  const url = new URL(`https://www.youtube-nocookie.com/embed/${data.source.youtube_id}`);
  url.searchParams.set('enablejsapi', '1');
  url.searchParams.set('rel', '0');
  url.searchParams.set('origin', window.location.origin);
  if (seconds > 0) url.searchParams.set('start', Math.floor(seconds));
  return url.href;
}

function showPosition(seconds) {
  if (!timeline || !Number.isFinite(seconds)) return;
  const position = Math.max(0, Math.min(data.source.duration_seconds, seconds));
  const { index, report } = timeline.setPosition(position);
  const bin = data.bins[index];
  byId('selectedTime').value = elapsed(position);
  byId('selectedRange').textContent = `${elapsed(bin.start_seconds)}–${elapsed(bin.end_seconds)}`;
  byId('sourceLink').href = `${data.source.url}&t=${Math.floor(position)}s`;
  for (const [buttonIndex, button] of [...byId('binButtons').children].entries()) {
    button.setAttribute('aria-pressed', String(buttonIndex === index));
  }
  const actions = data.activity_labels.filter((_, actionIndex) => bin.bits[actionIndex]);
  byId('selectedActions').replaceChildren(...actions.map(label => {
    const tag = document.createElement('span');
    tag.className = 'pill';
    tag.textContent = label.replace(/_/g, ' ');
    return tag;
  }));
  byId('reportCoverage').textContent = report
    ? `${elapsed(data.report.start_seconds)}–${elapsed(data.report.end_seconds)}`
    : 'No saved report for this interval';
}

function seek(seconds) {
  showPosition(seconds);
  if (playerReady) {
    player.seekTo(Math.min(seconds, data.source.duration_seconds), true);
    player.playVideo();
  } else {
    // Standard embed start parameter still works when the IFrame API is blocked.
    // It does not copy the source file to this host or call the model.
    byId('sourcePlayer').src = embedUrl(seconds);
  }
}

function renderIntervals() {
  byId('binButtons').replaceChildren(...data.bins.map((bin, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.style.flexGrow = bin.duration_seconds;
    button.setAttribute('aria-pressed', String(index === 0));
    button.textContent = `${elapsed(bin.start_seconds)}–${elapsed(bin.end_seconds)}`;
    button.addEventListener('click', () => seek(bin.start_seconds));
    return button;
  }));
  const table = byId('activityTable');
  const header = document.createElement('tr');
  const first = document.createElement('th');
  first.scope = 'col';
  first.textContent = 'TRACER action label';
  header.append(first);
  for (const bin of data.bins) {
    const cell = document.createElement('th');
    cell.scope = 'col';
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = `${elapsed(bin.start_seconds)}–${elapsed(bin.end_seconds)}`;
    button.setAttribute('aria-label', `Play source interval ${button.textContent}`);
    button.addEventListener('click', () => seek(bin.start_seconds));
    cell.append(button);
    header.append(cell);
  }
  table.tHead.replaceChildren(header);
  table.tBodies[0].replaceChildren(...data.activity_labels.map((label, index) => {
    const row = document.createElement('tr');
    const title = document.createElement('th');
    title.scope = 'row';
    title.textContent = label.replace(/_/g, ' ');
    row.append(title);
    for (const bin of data.bins) {
      const cell = document.createElement('td');
      cell.textContent = String(bin.bits[index]);
      row.append(cell);
    }
    return row;
  }));
}

function connectSourcePlayer() {
  byId('sourcePlayer').src = embedUrl();
  window.onYouTubeIframeAPIReady = () => {
    player = new window.YT.Player('sourcePlayer', {
      events: {
        onReady() {
          playerReady = true;
          byId('playbackState').textContent = 'Official source · playback follows timeline';
        },
        onError() {
          playerReady = false;
          byId('playbackState').textContent = 'Playback unavailable here — open source on YouTube';
        },
      },
    });
  };
  const script = document.createElement('script');
  script.src = 'https://www.youtube.com/iframe_api';
  script.onerror = () => { byId('playbackState').textContent = 'Embedded source · automatic position sync unavailable'; };
  document.head.append(script);
  window.setInterval(() => {
    if (playerReady && typeof player.getCurrentTime === 'function' && player.getPlayerState() === 1) {
      showPosition(player.getCurrentTime());
    }
  }, 500);
}

async function init() {
  try {
    const response = await fetch('./demo.json');
    if (!response.ok) throw new Error('Saved recording unavailable');
    data = await response.json();
    if (data.kind !== 'saved_fictional_tracer_recording' || data.source.youtube_id !== 'FUBVuvstPCs') throw new Error('Unexpected public fixture');
    timeline = createTracerTimeline({ data, onSeek: seek });
    renderIntervals();
    renderAnalysis(byId('reportBody'), data.report.markdown, {
      durationSeconds: data.source.duration_seconds, onTimestamp: seek,
    });
    showPosition(0);
    connectSourcePlayer();
  } catch (error) {
    byId('loadError').hidden = false;
    byId('minuteCaptionText').textContent = 'Saved observations could not be loaded.';
    console.error('TRACER recording initialization failed:', error);
  }
}

init();
