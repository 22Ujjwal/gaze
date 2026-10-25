/* Sidebar shell: page navigation (icons from Lucide, ISC license) plus an "On this page" index with scroll-spy.
   Progressive enhancement: without JS the header navigation stays visible. */
(() => {
  const icon = paths => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
  const icons = {
    home: icon('<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
    film: icon('<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/><path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/><path d="M17 16.5h4"/>'),
    activity: icon('<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>'),
    chart: icon('<path d="M5 21v-6"/><path d="M12 21V3"/><path d="M19 21V9"/>'),
    zap: icon('<path d="M15.914 4a1.5 1.5 0 00-2.474-1.561l-9 9A1.5 1.5 0 005.5 14h4.002a.5.5 0 01.471.666L8.086 20a1.5 1.5 0 002.475 1.56l9-9A1.5 1.5 0 0018.5 10h-3.997a.5.5 0 01-.472-.667z"/>'),
    checks: icon('<path d="M13 5h8"/><path d="M13 12h8"/><path d="M13 19h8"/><path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/>'),
    book: icon('<path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20"/>'),
    library: icon('<path d="m16 6 4 14"/><path d="M12 6v14"/><path d="M8 8v12"/><path d="M4 4v16"/>'),
    code: icon('<path d="m18 16 4-4-4-4"/><path d="m6 8-4 4 4 4"/><path d="m14.5 4-5 16"/>'),
    panel: icon('<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>'),
  };
  const pages = [
    ['/', 'Overview', 'home'],
    ['/library/', 'Library', 'library'],
    ['/documentary/', 'Documentary', 'film'],
    ['/tracer/', 'TRACER run', 'activity'],
    ['/benchmark/', 'Benchmark', 'chart'],
    ['/analyze/', 'Live demo', 'zap'],
  ];
  const more = [
    ['/features/', 'Features', 'checks'],
    ['/sources/', 'Sources', 'book'],
  ];
  // [element id, label, open this disclosure on click]
  const sections = {
    '/': [['source-cards', 'Recordings'], ['workflow', 'How it works', true]],
    '/library/': [['s-shelf', 'Episodes'], ['episodeDetail', 'Selected episode'], ['eventsTitle', 'Events'], ['reportTitle', 'Model report']],
    '/cases/': [['case-workspace', 'Recording'], ['inspection', 'Inspect a clip'], ['content-review', 'Content review', true], ['timeline-section', 'Timeline', true], ['s-method', 'Usage and provenance', true]],
    '/documentary/': [['workspace', 'Video'], ['contentReview', 'Content review', true], ['s-events', 'Events'], ['s-chapters', 'Chapters', true], ['s-summary', 'Summary', true], ['runDetails', 'Run details', true]],
    '/tracer/': [['s-video', 'Episode'], ['s-timeline', 'Timeline'], ['s-report', 'Report'], ['s-run', 'Run details', true]],
    '/benchmark/': [['results-workspace', 'Results'], ['benchmark-timeline', 'Timeline', true], ['answers-title', 'Answers'], ['s-method', 'How to read', true]],
    '/analyze/': [['unlock', 'Access'], ['workspace', 'Source video'], ['run-heading', 'Run'], ['result-panel', 'Answer']],
    '/features/': [['s-status', 'Status'], ['s-catalog', 'Catalog'], ['s-notes', 'Notes', true]],
    '/sources/': [['s-analyzed', 'Analyzed'], ['s-candidates', 'Candidates'], ['s-test', 'Test plan', true]],
  };
  const path = location.pathname.replace(/index\.html$/, '').replace(/\/?$/, '/') || '/';
  const here = path === '//' ? '/' : path;
  let pinned = true;
  try { pinned = localStorage.getItem('rail') !== 'collapsed'; } catch { /* storage unavailable */ }

  const link = ([href, label, key]) => `<a class="rail-link" href="${href}"${href === here ? ' aria-current="page"' : ''} title="${label}">${icons[key]}<span>${label}</span></a>`;
  const rail = document.createElement('aside');
  rail.className = 'rail';
  rail.setAttribute('aria-label', 'Site');
  rail.innerHTML = `
    <div class="rail-top"><a class="rail-brand" href="/" aria-label="Argon Hospital home"><img src="/assets/mark.svg" alt="" width="32" height="32"><b>Argon<span>Hospital</span></b></a>
      <button class="rail-toggle" type="button" aria-label="Collapse sidebar" aria-expanded="${pinned}">${icons.panel}</button></div>
    <nav class="rail-nav" aria-label="Pages">${pages.map(link).join('')}</nav>
    <div class="rail-sections" aria-label="On this page"><p class="rail-label">On this page</p><ol></ol></div>
    <nav class="rail-more" aria-label="More">${more.map(link).join('')}
      <a class="rail-link" href="https://github.com/Ali-Maq/argon-hospital" target="_blank" rel="noopener noreferrer" title="Code">${icons.code}<span>Code ↗</span></a></nav>`;
  document.documentElement.classList.add('has-rail');
  document.documentElement.classList.toggle('rail-collapsed', !pinned);
  document.body.prepend(rail);

  const list = rail.querySelector('.rail-sections ol');
  const entries = (sections[here] || []).map(([id, label, open]) => ({ id, label, open }));
  for (const entry of entries) {
    const item = document.createElement('li');
    item.innerHTML = `<a href="#${entry.id}"></a>`;
    item.firstChild.textContent = entry.label;
    item.firstChild.addEventListener('click', event => {
      const target = document.getElementById(entry.id);
      if (!target) return;
      event.preventDefault();
      if (entry.open) { const d = target.matches('details') ? target : target.querySelector('details'); if (d) d.open = true; }
      target.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
      history.replaceState(null, '', `#${entry.id}`);
    });
    entry.item = item;
    list.append(item);
  }

  const visible = entry => { const el = document.getElementById(entry.id); return el && !el.hidden && el.getClientRects().length > 0; };
  const refresh = () => {
    let active = null;
    for (const entry of entries) {
      const shown = visible(entry);
      entry.item.hidden = !shown;
      if (shown && document.getElementById(entry.id).getBoundingClientRect().top <= window.innerHeight * 0.35) active = entry;
    }
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) active = [...entries].reverse().find(visible) || active;
    for (const entry of entries) entry.item.firstChild.toggleAttribute('aria-current', entry === (active || entries.find(visible)));
    rail.querySelector('.rail-sections').hidden = !entries.some(visible);
  };
  let frame = 0;
  const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(refresh); };
  addEventListener('scroll', schedule, { passive: true });
  addEventListener('resize', schedule);
  new MutationObserver(schedule).observe(document.body, { attributes: true, attributeFilter: ['hidden'], subtree: true, childList: true });
  refresh();

  rail.querySelector('.rail-toggle').addEventListener('click', () => {
    pinned = !pinned;
    document.documentElement.classList.toggle('rail-collapsed', !pinned);
    rail.querySelector('.rail-toggle').setAttribute('aria-expanded', String(pinned));
    try { localStorage.setItem('rail', pinned ? 'open' : 'collapsed'); } catch { /* storage unavailable */ }
    schedule();
  });
})();
