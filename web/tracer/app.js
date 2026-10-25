import { renderAnalysis } from '../assets/state.mjs';
import { elapsed } from './source-time.mjs';
import { createLocalRecording } from '../assets/local-recording.mjs';

const byId = id => document.getElementById(id);
const localPlayback = ['127.0.0.1', 'localhost'].includes(window.location.hostname);
let data = null;
let season = null;
let player = null;
let sourceCheck = null;

const localRecording = createLocalRecording({
  input: byId('localRecording'), status: byId('localRecordingStatus'),
  useUnverified: byId('useUnverifiedRecording'),
  onReset() {
    sourceCheck?.abort();
    sourceCheck = null;
    unavailableVideo('Open your recording', 'Choose the matching episode to play it beside the saved analysis.');
  },
  onReady(url, { verified }) {
    bindPlayback(url, verified ? 'Verified source · local playback' : 'Local copy · alignment unverified');
  },
});

function bindPlayback(url, label) {
  const episode = data;
  player = byId('sourcePlayer');
  player.src = url;
  player.setAttribute('aria-label', `${episode.source.title} local source video`);
  player.onerror = () => {
    if (data !== episode) return;
    unavailableVideo('Original video unavailable', 'This file could not play. Choose a browser-compatible MP4, WebM or MOV copy.');
  };
  player.ontimeupdate = () => showPosition(player.currentTime);
  player.onloadedmetadata = () => { player.currentTime = Number(byId('sourceSeek').value); };
  player.load();
  byId('localVideoFrame').hidden = false;
  byId('protectedSource').hidden = true;
  byId('playbackState').textContent = label;
}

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
  byId('playbackDuration').textContent = duration;
  byId('sourceSeek').max = String(data.source.duration_seconds);
  byId('reportCoverage').textContent = `00:00–${duration}`;
  byId('sourceHash').textContent = data.source.sha256;
  byId('modelName').textContent = data.model;
  byId('tokenCount').textContent = data.run.total_tokens.toLocaleString();
  byId('tracerRunPeek').textContent = `${data.model} · ${data.run.total_tokens.toLocaleString()} tokens reported · one saved whole-video request`;
  byId('remoteCleanup').textContent = data.run.remote_cleanup === 'deletion_accepted'
    ? 'Deletion accepted by provider API' : 'Deletion was not confirmed';
  renderEvents();
  renderAnalysis(byId('reportBody'), data.report.markdown, {
    durationSeconds: data.source.duration_seconds,
    onTimestamp: seconds => seek(seconds, true),
  });
  showPosition(0);
}

function chooseEpisode(episodeId) {
  const episode = season.episodes.find(item => item.id === episodeId);
  if (!episode) return;
  data = episode;
  localRecording.selectSource(data.source);
  unavailableVideo(localPlayback ? 'Checking original video…' : 'Original video not published',
    localPlayback ? 'Checking whether this server provides the selected recording. The saved timeline remains available.'
      : 'This site does not host the original recording. Explore its saved timeline and model report below.');
  const url = new URL(window.location.href);
  url.searchParams.set('episode', episode.id);
  window.history.replaceState(null, '', url);
  hydratePage();
  if (localPlayback) void checkLocalPlayback(episode);
}

function renderEpisodePicker() {
  const select = byId('episodeSelect');
  select.replaceChildren(...season.episodes.map(episode => {
    const option = document.createElement('option');
    option.value = episode.id;
    option.textContent = episode.source.title;
    return option;
  }));
  const requested = new URL(window.location.href).searchParams.get('episode');
  select.value = season.episodes.some(item => item.id === requested) ? requested : season.default_episode;
  select.addEventListener('change', () => chooseEpisode(select.value));
  chooseEpisode(select.value);
}

function unavailableVideo(title, detail) {
  const video = byId('sourcePlayer');
  video.onerror = null;
  video.ontimeupdate = null;
  video.onloadedmetadata = null;
  video.pause();
  video.removeAttribute('src');
  video.load();
  player = null;
  byId('localVideoFrame').hidden = true;
  byId('protectedSource').hidden = false;
  byId('sourceAvailabilityTitle').textContent = title;
  byId('sourceAvailabilityDetail').textContent = detail;
  byId('playbackState').textContent = 'Saved timeline · video unavailable';
}

async function checkLocalPlayback(episode) {
  const filename = episode.source.local_video;
  if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]*\.(mp4|webm|mov)$/.test(filename || '')) {
    unavailableVideo('Original video unavailable', 'No local source path is available for this episode. Its saved timeline remains available.');
    return;
  }
  const controller = new AbortController();
  sourceCheck = controller;
  const timeout = setTimeout(() => controller.abort(), 5000);
  try {
    const path = `/tracer/${filename}`;
    const response = await fetch(path, { method: 'HEAD', cache: 'no-store', signal: controller.signal });
    if (sourceCheck !== controller || data !== episode) return;
    if (!response.ok || !/^video\//i.test(response.headers.get('Content-Type') || '')) {
      throw new Error('Original video is not available');
    }
    bindPlayback(path, 'Local server copy · alignment unverified');
  } catch {
    if (sourceCheck !== controller || data !== episode) return;
    unavailableVideo('Original video unavailable', 'This server does not provide this episode’s original recording. Its saved timeline and model report remain available.');
  } finally {
    clearTimeout(timeout);
    if (sourceCheck === controller) sourceCheck = null;
  }
}

async function init() {
  try {
    const response = await fetch('./season.json');
    if (!response.ok) throw new Error('Saved recording unavailable');
    season = await response.json();
    if (season.kind !== 'saved_whole_video_season' || !Array.isArray(season.episodes)
        || season.episodes.length !== 6 || season.episodes.some(episode => !episode.events.length)) {
      throw new Error('Unexpected public fixture');
    }
    renderEpisodePicker();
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
