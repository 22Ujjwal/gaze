import { renderAnalysis } from '../assets/state.mjs';
import { elapsed } from '../tracer/source-time.mjs';
import { createLocalRecording } from '../assets/local-recording.mjs';

const byId = id => document.getElementById(id);
const localPlayback = ['127.0.0.1', 'localhost'].includes(window.location.hostname);
let season;
let selected;
let player;
let sourceCheck;

const localRecording = createLocalRecording({
  input: byId('localRecording'), status: byId('localRecordingStatus'),
  useUnverified: byId('useUnverifiedRecording'),
  onReset() {
    sourceCheck?.abort();
    sourceCheck = null;
    unavailableVideo('Open your recording', 'Choose the matching episode to play it beside the saved analysis.');
    if (selected) renderSelectedEvidence();
  },
  onReady(url, { verified }) {
    bindPlayback(url, verified ? 'Verified source · local playback' : 'Local copy · alignment unverified');
  },
});

function bindPlayback(url, label) {
  const episode = selected;
  player = byId('libraryVideo');
  player.src = url;
  player.setAttribute('aria-label', `${episode.source.title} local source video`);
  player.onerror = () => {
    if (selected !== episode) return;
    unavailableVideo('Original video unavailable', 'This file could not play. Choose a browser-compatible MP4, WebM or MOV copy.');
    renderSelectedEvidence();
  };
  player.load();
  byId('libraryVideoFrame').hidden = false;
  byId('libraryProtected').hidden = true;
  byId('playbackLabel').textContent = label;
  renderSelectedEvidence();
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function episodeNumber(id) {
  return Number(id.slice(-2));
}

function description(episode) {
  return episode.events[0]?.summary || 'No saved event summary is available.';
}

function seekAndPlay(seconds) {
  if (!player) return;
  const target = Math.min(Math.max(Number(seconds) || 0, 0), selected.source.duration_seconds);
  const seek = () => {
    player.currentTime = target;
    const play = () => player.play().catch(() => {});
    if (player.seeking) player.onseeked = () => { player.onseeked = null; play(); };
    else play();
  };
  if (player.readyState >= HTMLMediaElement.HAVE_METADATA) seek();
  else player.onloadedmetadata = () => { player.onloadedmetadata = null; seek(); };
}

function renderShelf() {
  byId('episodeShelf').replaceChildren(...season.episodes.map(episode => {
    const article = node('article', null, 'library-card');
    article.dataset.episode = episode.id;
    const cover = node('div', null, 'library-cover');
    const number = node('span', String(episodeNumber(episode.id)).padStart(2, '0'), 'cover-number');
    const duration = node('span', elapsed(episode.source.duration_seconds), 'cover-duration');
    cover.append(node('span', 'THE PITT · SEASON 1', 'eyebrow'), number, duration);
    const body = node('div', null, 'library-card-body');
    const status = node('span', `${episode.events.length} events · Result saved`, 'availability');
    body.append(status, node('h3', episode.source.title), node('p', description(episode)));
    const open = node('button', 'Open saved analysis →', 'library-open');
    open.type = 'button';
    open.addEventListener('click', () => selectEpisode(episode.id, true));
    body.append(open);
    article.append(cover, body);
    return article;
  }));
}

function renderEvents() {
  byId('eventList').replaceChildren(...selected.events.map(event => {
    const button = node('button', null, 'library-event');
    button.type = 'button';
    button.disabled = !player;
    button.append(node('span', elapsed(event.start_seconds), 'mono'), node('strong', event.title), node('span', event.summary));
    button.addEventListener('click', () => seekAndPlay(event.start_seconds));
    return button;
  }));
}

function renderSelectedEvidence() {
  renderEvents();
  byId('eventsTitle').textContent = player ? 'Jump into the recording' : 'Saved observations';
  renderAnalysis(byId('libraryReport'), selected.report.markdown, {
    durationSeconds: selected.source.duration_seconds,
    onTimestamp: player ? seekAndPlay : undefined,
  });
}

function unavailableVideo(title, detail) {
  const video = byId('libraryVideo');
  video.onerror = null;
  video.onloadedmetadata = null;
  video.onseeked = null;
  video.pause();
  video.removeAttribute('src');
  video.load();
  player = null;
  byId('libraryVideoFrame').hidden = true;
  byId('libraryProtected').hidden = false;
  byId('libraryAvailabilityTitle').textContent = title;
  byId('libraryAvailabilityDetail').textContent = detail;
  byId('playbackLabel').textContent = 'Saved analysis · video unavailable';
}

async function checkLocalSource(episode) {
  // A local hostname does not imply the private recordings are served here.
  // Probe only this episode's named original; never substitute a prepared job's source.
  const filename = episode.source.local_video;
  if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]*\.(mp4|webm|mov)$/.test(filename || '')) {
    unavailableVideo('Original video unavailable', 'No local source path is available for this episode. Its saved analysis and provenance remain available below.');
    return;
  }
  const controller = new AbortController();
  sourceCheck = controller;
  const timeout = setTimeout(() => controller.abort(), 5000);
  const path = `/tracer/${filename}`;
  try {
    const response = await fetch(path, { method: 'HEAD', cache: 'no-store', signal: controller.signal });
    if (sourceCheck !== controller || selected !== episode) return;
    if (!response.ok || !/^video\//i.test(response.headers.get('Content-Type') || '')) {
      throw new Error('Original video is not available');
    }
    bindPlayback(path, 'Local server copy · alignment unverified');
  } catch {
    if (sourceCheck !== controller || selected !== episode) return;
    unavailableVideo('Original video unavailable', 'This server does not provide this episode’s original recording. Its saved analysis and provenance remain available below.');
    renderSelectedEvidence();
  } finally {
    clearTimeout(timeout);
    if (sourceCheck === controller) sourceCheck = null;
  }
}

function downloadSelected() {
  const url = URL.createObjectURL(new Blob([JSON.stringify(selected, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = `argon-${selected.id}-analysis.json`;
  link.click();
  URL.revokeObjectURL(url);
}

function selectEpisode(id, shouldScroll = false) {
  sourceCheck?.abort();
  sourceCheck = null;
  selected = season.episodes.find(episode => episode.id === id) || season.episodes[0];
  localRecording.selectSource(selected.source);
  unavailableVideo(localPlayback ? 'Checking original video…' : 'Original video not published',
    localPlayback ? 'Checking whether this server provides the selected recording. Saved analysis is available below.'
      : 'This site does not host the original recording. Its saved analysis and provenance remain available below.');
  const url = new URL(window.location.href);
  url.searchParams.set('episode', selected.id);
  window.history.replaceState(null, '', url);
  for (const card of byId('episodeShelf').children) card.classList.toggle('selected', card.dataset.episode === selected.id);
  byId('detailTitle').textContent = selected.source.title;
  byId('detailKicker').textContent = `SEASON 1 · EPISODE ${episodeNumber(selected.id)}`;
  byId('detailDescription').textContent = `${selected.events.length} timestamped observations from one complete whole-video analysis.`;
  byId('detailDuration').textContent = elapsed(selected.source.duration_seconds);
  byId('resultHeading').textContent = selected.events[0].title;
  byId('resultSummary').textContent = description(selected);
  byId('resultModel').textContent = selected.model;
  byId('resultTokens').textContent = selected.run.total_tokens.toLocaleString();
  byId('resultCleanup').textContent = selected.run.remote_cleanup === 'deletion_accepted' ? 'Deletion accepted' : 'Not confirmed';
  byId('resultHash').textContent = selected.source.sha256;
  byId('eventsCoverage').textContent = `00:00–${elapsed(selected.source.duration_seconds)}`;
  byId('timelineLink').href = `/tracer/?episode=${selected.id}`;
  renderSelectedEvidence();
  if (localPlayback) void checkLocalSource(selected);
  byId('episodeDetail').hidden = false;
  if (shouldScroll) byId('episodeDetail').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function init() {
  try {
    const response = await fetch('/tracer/season.json');
    if (!response.ok) throw new Error('Season data unavailable');
    season = await response.json();
    if (season.kind !== 'saved_whole_video_season' || season.episodes?.length !== 6) throw new Error('Unexpected season data');
    byId('episodeCount').textContent = season.episodes.length;
    byId('eventCount').textContent = season.episodes.reduce((total, episode) => total + episode.events.length, 0);
    byId('tokenTotal').textContent = season.episodes.reduce((total, episode) => total + episode.run.total_tokens, 0).toLocaleString();
    renderShelf();
    const requested = new URL(window.location.href).searchParams.get('episode');
    selectEpisode(season.episodes.some(episode => episode.id === requested) ? requested : season.default_episode);
    byId('downloadResult').addEventListener('click', downloadSelected);
  } catch (error) {
    byId('episodeShelf').replaceChildren();
    byId('libraryError').hidden = false;
    console.error('Episode library initialization failed:', error);
  }
}

init();
