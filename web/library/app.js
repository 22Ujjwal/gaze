import { renderAnalysis } from '../assets/state.mjs';
import { elapsed } from '../tracer/source-time.mjs';

const byId = id => document.getElementById(id);
const localPlayback = ['127.0.0.1', 'localhost'].includes(window.location.hostname);
let season;
let selected;
let player;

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
    if (player.seeking) player.addEventListener('seeked', play, { once: true });
    else play();
  };
  if (player.readyState >= HTMLMediaElement.HAVE_METADATA) seek();
  else player.addEventListener('loadedmetadata', seek, { once: true });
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
    const open = node('button', 'Open video & result →', 'library-open');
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
    button.append(node('span', elapsed(event.start_seconds), 'mono'), node('strong', event.title), node('span', event.summary));
    button.addEventListener('click', () => seekAndPlay(event.start_seconds));
    return button;
  }));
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
  selected = season.episodes.find(episode => episode.id === id) || season.episodes[0];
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
  renderEvents();
  renderAnalysis(byId('libraryReport'), selected.report.markdown, {
    durationSeconds: selected.source.duration_seconds,
    onTimestamp: seekAndPlay,
  });
  if (player) {
    player.pause();
    player.src = `/tracer/${selected.source.local_video}`;
    player.setAttribute('aria-label', `${selected.source.title} local source video`);
    player.load();
  }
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
    if (localPlayback) {
      player = byId('libraryVideo');
      byId('libraryVideoFrame').hidden = false;
      byId('libraryProtected').hidden = true;
      byId('playbackLabel').textContent = 'Local source · timestamps seek playback';
    }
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
