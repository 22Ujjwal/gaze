'use strict';

// Public, curated demo data only. Model credentials and private run files stay local.
const steps = {
  source: ['SOURCE PREPARATION', 'The complete 218.87-second video becomes three 60-second clips and one 38.87-second clip. Audio remains present. Every clip has an exact source offset and a media hash.', 'Local disk · no model call'],
  perception: ['ARGON PERCEPTION', 'Four model calls inspect the clips and return captions plus 15 activity labels. The upstream prompt is designed for bedside video; edited scenes are a known mismatch. These labels have not been human-validated.', 'Inline video · 4 calls'],
  report: ['TIMELINE & REPORT', 'TRACER builds a deterministic minute-level timeline. One Argon call creates a contextualized report. No patient chart, medications or clinical measurements were supplied for this fictional source.', 'Local timeline · 1 report call'],
  agent: ['QUESTION & TOOL LOOP', 'The agent reads reports and timelines, and can ask to inspect raw video. Two saved questions used four agent calls plus one video inspection call. That inspection uploaded one minute through the Files API and requested deletion.', 'Files API · no GCS'],
};

document.querySelectorAll('.flow-node').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.flow-node').forEach(item => {
      const selected = item === button;
      item.classList.toggle('selected', selected);
      item.setAttribute('aria-pressed', String(selected));
    });
    const [label, description, transport] = steps[button.dataset.step];
    document.getElementById('flow-label').textContent = label;
    document.getElementById('flow-description').textContent = description;
    document.getElementById('flow-transport').textContent = transport;
  });
});

function renderDemo(data) {
  const number = new Intl.NumberFormat('en-US');
  document.getElementById('call-count').textContent = number.format(data.tracer_run.model_calls);
  document.getElementById('token-count').textContent = number.format(data.tracer_run.total_tokens);
  const roles = document.getElementById('role-bars');
  for (const role of data.tracer_run.roles) {
    const row = document.createElement('div');
    row.className = 'role-row';
    const label = document.createElement('div');
    label.className = 'role-row-label';
    const name = document.createElement('span');
    name.textContent = `${role.label} · ${role.calls} ${role.calls === 1 ? 'call' : 'calls'}`;
    const tokens = document.createElement('span');
    tokens.textContent = number.format(role.total_tokens);
    label.append(name, tokens);
    const track = document.createElement('div');
    track.className = 'role-track';
    const fill = document.createElement('div');
    fill.className = 'role-fill';
    fill.style.width = `${role.total_tokens / data.tracer_run.total_tokens * 100}%`;
    track.append(fill);
    row.append(label, track);
    roles.append(row);
  }

  let active = data.segments[0];
  const segmentButtons = document.getElementById('segment-buttons');
  const selectSegment = segment => {
    active = segment;
    document.getElementById('segment-range').textContent = segment.range;
    document.getElementById('segment-title').textContent = segment.title;
    document.getElementById('segment-summary').textContent = segment.summary;
    document.getElementById('segment-meta').textContent = `${number.format(segment.total_tokens)} tokens · ${segment.duration_seconds.toFixed(2).replace('.00', '')}s source clip`;
    const tags = document.getElementById('segment-tags');
    tags.replaceChildren(...segment.tags.map(label => {
      const tag = document.createElement('span');
      tag.textContent = label;
      return tag;
    }));
    document.querySelectorAll('.segment-button').forEach(button => {
      button.setAttribute('aria-pressed', String(Number(button.dataset.start) === segment.start_seconds));
    });
  };
  data.segments.forEach((segment, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'segment-button';
    button.dataset.start = segment.start_seconds;
    button.style.flex = String(segment.duration_seconds);
    button.textContent = `0${index + 1}`;
    button.setAttribute('aria-label', `Inspect ${segment.range}: ${segment.title}`);
    button.setAttribute('aria-pressed', String(index === 0));
    button.addEventListener('click', () => selectSegment(segment));
    segmentButtons.append(button);
  });
  const ruler = document.getElementById('time-ruler');
  const boundaries = [...data.segments.map(segment => segment.start_seconds), data.source.duration_seconds];
  boundaries.forEach((seconds, index) => {
    const tick = document.createElement('span');
    const rounded = Math.round(seconds);
    tick.textContent = `${String(Math.floor(rounded / 60)).padStart(2, '0')}:${String(rounded % 60).padStart(2, '0')}`;
    if (index === boundaries.length - 1) tick.style.right = '0';
    else tick.style.left = `${seconds / data.source.duration_seconds * 100}%`;
    if (index > 0 && index < boundaries.length - 1) tick.style.transform = 'translateX(-50%)';
    ruler.append(tick);
  });
  document.getElementById('jump-to-scene').addEventListener('click', () => {
    document.getElementById('source-player').src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(data.source.youtube_id)}?rel=0&start=${Math.floor(active.start_seconds)}&autoplay=1`;
    document.getElementById('source-link').href = `${data.source.url}&t=${Math.floor(active.start_seconds)}s`;
  });
  selectSegment(active);

  // The whole-video result is deliberately separate: never relabel a chunked run.
  if (data.whole_video_run?.status === 'complete') {
    document.getElementById('whole-status').textContent = 'Tested';
    document.getElementById('whole-status').classList.remove('neutral');
    document.getElementById('whole-description').textContent = data.whole_video_run.description;
    document.getElementById('whole-details').replaceChildren(...data.whole_video_run.details.map(text => {
      const item = document.createElement('li');
      item.textContent = text;
      return item;
    }));
    document.getElementById('whole-foot').textContent = data.whole_video_run.note;
  }
}

fetch('demo.json').then(response => {
  if (!response.ok) throw new Error(`Saved demo unavailable (${response.status})`);
  return response.json();
}).then(renderDemo).catch(() => {
  document.getElementById('load-error').hidden = false;
});
