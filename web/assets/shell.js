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
    search: icon('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'),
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

  // Each page is split into named panels; the sidebar shows one at a time.
  // A panel is a list of elements (resolved on every refresh, since the pages render after load).
  const $ = selector => document.querySelector(selector);
  const id = name => document.getElementById(name);
  // Titles, notices and errors travel with a panel but never decide whether it exists.
  const extras = new WeakSet();
  const aux = (...els) => { for (const el of els) if (el) extras.add(el); return els; };
  const kids = (host, skip = []) => { const h = id(host); return h ? [h, ...aux(...[...h.children].filter(c => !skip.some(s => c.matches(s))))] : []; };
  const inside = (host, ...selectors) => { const h = id(host); return h ? [h, ...aux(...[...h.children].filter(c => selectors.some(s => c.matches(s))))] : []; };
  const only = (host, ...selectors) => { const h = id(host); const hit = h && selectors.map(s => h.querySelector(s)); return hit && hit.every(Boolean) ? [h, ...hit] : []; };
  const panels = {
    '/': [
      ['recordings', 'Recordings', () => [...aux($('.study-intro'), id('catalog-error'), $('.overview-bottom')), id('source-cards')]],
      ['how', 'How it works', () => [id('workflow')]],
    ],
    '/library/': [
      ['episodes', 'Episodes', () => [...aux($('.library-intro'), id('libraryError')), id('s-shelf')]],
      ['watch', 'Watch', () => kids('episodeDetail', ['.library-events', '.library-report'])],
      ['events', 'Events', () => only('episodeDetail', '.library-events')],
      ['report', 'Model report', () => only('episodeDetail', '.library-report')],
    ],
    '/documentary/': [
      ['watch', 'Watch', () => [...aux($('.documentary-intro'), id('loadError')), ...kids('workspace', ['#contentReview', '#s-events', '#s-chapters', '#s-summary']),
        ...inside('s-events', '.event-vocabulary', '.storyline-wrap', '#zoomIndicator', '#zoomableRegion', '.timeline-labels')]],
      ['events', 'Events', () => [...inside('workspace'), ...inside('s-events', '.section-row', '.filters', 'details.fold', '#unplacedPanel', '.storyline-notes'), ...aux(id('unplacedPanel'))]],
      ['chapters', 'Chapters', () => only('workspace', '#s-chapters')],
      ['summary', 'Summary', () => only('workspace', '#s-summary')],
      ['review', 'Content review', () => only('workspace', '#contentReview')],
      ['run', 'Run details', () => [id('runDetails')]],
    ],
    '/tracer/': [
      ['watch', 'Watch', () => [...aux($('.tracer-intro'), id('loadError')), ...kids('s-video', ['#s-report'])]],
      ['report', 'Report', () => only('s-video', '#s-report')],
      ['run', 'Run details', () => [id('s-run')]],
    ],
    '/benchmark/': [
      ['results', 'Results', () => [...aux($('.study-intro'), id('results-error')), ...kids('results-workspace', ['#evidence-review', '#benchmark-timeline', '.answer-section'])]],
      ['timeline', 'Timeline', () => only('results-workspace', '#benchmark-timeline')],
      ['answers', 'Answers', () => only('results-workspace', '.answer-section')],
      ['evidence', 'Evidence review', () => only('results-workspace', '#evidence-review')],
      ['method', 'How to read', () => [id('s-method')]],
    ],
    '/cases/': [
      ['watch', 'Watch', () => [...aux($('.case-intro'), id('case-error')), ...kids('case-workspace', ['#inspection', '#content-review', '#timeline-section'])]],
      ['inspect', 'Inspect a clip', () => only('case-workspace', '#inspection')],
      ['timeline', 'Timeline', () => only('case-workspace', '#timeline-section')],
      ['review', 'Content review', () => only('case-workspace', '#content-review')],
      ['method', 'Usage and provenance', () => [id('s-method')]],
    ],
    '/analyze/': [
      ['access', 'Access', () => [...aux($('.page-heading')), id('unlock')]],
      ['video', 'Your video', () => kids('workspace', ['#run-panel'])],
      ['run', 'Processing', () => only('workspace', '#run-panel')],
      ['clips', 'Clips & evidence', () => [id('parallel-panel')]],
      ['answer', 'Answer', () => [id('result-panel')]],
    ],
    '/features/': [
      ['status', 'Status', () => [...aux($('.catalog-intro')), id('s-status')]],
      ['catalog', 'Catalog', () => [id('s-catalog')]],
      ['notes', 'Notes', () => [id('s-notes')]],
    ],
    '/sources/': [
      ['analyzed', 'Analyzed', () => [...aux($('.sources-intro')), id('s-analyzed')]],
      ['candidates', 'Candidates', () => [id('s-candidates')]],
      ['test', 'Test plan', () => [id('s-test')]],
    ],
  };
  // Clicking one of these moves to the panel that shows the result (e.g. a seek lands on the video).
  const jumps = {
    '/library/': [['#episodeShelf a, #episodeShelf button', 'watch'], ['#eventList button, #eventList a', 'watch']],
    '/documentary/': [['#manualEventsTableBody tr', 'watch'], ['#s-chapters button', 'watch'], ['#s-summary button', 'watch']],
    '/cases/': [['.manual-event-block, #manualEventsTableBody tr, [data-source-seek]', 'watch']],
    '/analyze/': [['[data-source-seek]', 'video']],
  };
  // Panels that reveal themselves step by step open as soon as they appear.
  const follow = { '/analyze/': true };
  const path = location.pathname.replace(/index\.html$/, '').replace(/\/?$/, '/') || '/';
  const here = path === '//' ? '/' : path;
  const defs = (panels[here] || []).map(([key, label, els]) => ({ key, label, els }));
  let pinned = true;
  try { pinned = localStorage.getItem('rail') !== 'collapsed'; } catch { /* storage unavailable */ }
  const instant = { top: 0, behavior: 'instant' };
  const decode = value => { try { return decodeURIComponent(value); } catch { return value; } };

  // Case pages are opened from the overview; give them their own entry so the sidebar names the page you are on.
  if (here === '/cases/') pages.splice(1, 0, ['/cases/', 'Case evidence', 'search']);
  const owner = here;
  const link = ([href, label, key]) => `<a class="rail-link" href="${href}"${href === owner ? ' aria-current="page"' : ''} title="${label}">${icons[key]}<span>${label}</span></a>`;
  const nested = ([href, label, key]) => link([href, label, key]) + (href === owner && defs.length ? '<ol class="rail-panels" aria-label="Panels on this page"></ol>' : '');
  const rail = document.createElement('aside');
  rail.className = 'rail';
  rail.setAttribute('aria-label', 'Site');
  rail.innerHTML = `
    <div class="rail-top"><a class="rail-brand" href="/" aria-label="Gaze by Argon home"><img src="/assets/mark.svg" alt="" width="32" height="32"><b>Gaze<span>by Argon</span></b></a>
      <button class="rail-toggle" type="button" aria-label="${pinned ? 'Collapse' : 'Expand'} sidebar" aria-expanded="${pinned}">${icons.panel}</button></div>
    <nav class="rail-nav" aria-label="Pages">${pages.map(nested).join('')}</nav>
    <nav class="rail-more" aria-label="More">${more.map(nested).join('')}
      <a class="rail-link" href="https://github.com/Ali-Maq/argon-hospital" target="_blank" rel="noopener noreferrer" title="Code">${icons.code}<span>Code ↗</span></a></nav>
    <span class="sr-only" id="rail-status" role="status"></span>`;
  // The script runs before the page body is parsed, so the rail is in place for the first paint (no pop-in, no layout shift).
  document.documentElement.classList.add('has-rail');
  document.documentElement.classList.toggle('rail-collapsed', !pinned);
  const anchor = document.currentScript;
  if (anchor && anchor.parentNode) anchor.before(rail); else document.body.prepend(rail);

  const toggle = rail.querySelector('.rail-toggle');
  toggle.addEventListener('click', () => {
    pinned = !pinned;
    document.documentElement.classList.toggle('rail-collapsed', !pinned);
    toggle.setAttribute('aria-expanded', String(pinned));
    toggle.setAttribute('aria-label', `${pinned ? 'Collapse' : 'Expand'} sidebar`);
    try { localStorage.setItem('rail', pinned ? 'open' : 'collapsed'); } catch { /* storage unavailable */ }
  });
  // Clicking the page you are already on scrolls to the top instead of reloading it.
  rail.addEventListener('click', event => {
    const a = event.target.closest('a.rail-link[aria-current="page"], a.rail-brand');
    if (!a || event.button || event.metaKey || event.ctrlKey || event.shiftKey || a.target) return;
    if (new URL(a.href).pathname === here) { event.preventDefault(); scrollTo(instant); }
  });
  // Warm the next page while the pointer is over its link. Prefetch only: nothing runs until you click.
  if (HTMLScriptElement.supports?.('speculationrules')) {
    const rules = document.createElement('script');
    rules.type = 'speculationrules';
    rules.textContent = JSON.stringify({ prefetch: [{ where: { and: [{ href_matches: '/*' }, { not: { href_matches: ['/analyze/*', '/*#*'] } }, { not: { selector_matches: '[target=_blank]' } }] }, eagerness: 'moderate' }] });
    document.head.append(rules);
  }
  if (!defs.length) { document.documentElement.classList.add('shell-ready'); return; }

  // Panel mode is desktop-only; below 1000px every section stays visible and the header nav is used.
  const wide = matchMedia('(min-width:1000px)');
  const list = rail.querySelector('.rail-panels');
  defs.forEach((def, index) => {
    const item = document.createElement('li');
    item.innerHTML = '<a href="#"><kbd></kbd><span></span></a>';
    const a = item.firstChild;
    a.href = `#${def.key}`;
    a.querySelector('span').textContent = def.label;
    a.querySelector('kbd').textContent = index + 1;
    a.addEventListener('click', event => { event.preventDefault(); show(def.key); });
    def.item = item;
    list.append(item);
  });

  let active = null;
  let chosen = false; // until someone picks a panel, the first one that has content stays in front
  let pending = '';   // deep link to content that was still rendering at load
  let settled = false;
  let shown = new Set();
  let known = new Set();
  let nav = 0;
  const opened = new WeakSet();
  const wasAvailable = new Set();
  const members = def => def.els().filter(Boolean);
  const available = def => { const core = members(def).filter(el => !extras.has(el)); return core.length > 0 && core.every(el => !el.closest('[hidden]')); };
  const reduced = () => matchMedia('(prefers-reduced-motion:reduce)').matches;
  const pauseMedia = els => {
    for (const el of els) {
      el.querySelectorAll?.('video').forEach(v => v.pause());
      const frames = el.matches?.('iframe') ? [el] : [...(el.querySelectorAll?.('iframe') || [])];
      for (const f of frames) try { f.contentWindow.postMessage(JSON.stringify({ event: 'command', func: 'pauseVideo', args: [] }), '*'); } catch { /* cross-origin player not ready */ }
    }
  };
  // Shows the active panel's elements. Elements that were already visible (shared hosts) are left alone;
  // only the ones that newly appear get the enter animation, outermost first.
  const apply = (animate = false) => {
    document.documentElement.classList.toggle('has-panels', wide.matches);
    const all = new Set(defs.flatMap(members));
    known = all;
    const on = new Set(wide.matches && active ? members(active) : all);
    const entering = [];
    for (const el of all) {
      el.toggleAttribute('data-off', !on.has(el));
      if (on.has(el) && !shown.has(el)) entering.push(el);
    }
    shown = on;
    let number = 0;
    for (const def of defs) {
      const ok = available(def);
      def.item.hidden = settled && !ok;
      def.item.classList.toggle('pending', !ok);
      if (ok) def.item.querySelector('kbd').textContent = ++number;
      const a = def.item.firstChild;
      if (def === active) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    }
    // A panel with no page title above it gets breathing room instead of touching the top edge.
    const main = $('main');
    if (main) {
      const lead = wide.matches ? [...main.children].find(c => !c.hasAttribute('data-off') && !c.hidden && c.tagName !== 'SCRIPT') : null;
      for (const c of main.querySelectorAll(':scope > .panel-lead')) if (c !== lead) c.classList.remove('panel-lead');
      if (lead && !/intro|page-heading/.test(lead.className)) lead.classList.add('panel-lead');
    }
    const roots = entering.filter(el => !entering.some(other => other !== el && other.contains(el)));
    if (animate && wide.matches && !reduced()) {
      for (const el of roots) {
        el.setAttribute('data-enter', '');
        const done = event => { if (event.target === el) { el.removeAttribute('data-enter'); el.removeEventListener('animationend', done); } };
        el.addEventListener('animationend', done);
      }
    }
    return roots;
  };
  function show(key, { scroll = true, user = true } = {}) {
    const next = defs.find(def => def.key === key && available(def));
    if (!next) return false;
    nav++;
    if (user) {
      pending = '';
      chosen = true;
      try { history.replaceState(null, '', `#${key}`); } catch { /* ignore */ }
    }
    if (next === active) return true;
    if (active) {
      // Shared containers stay on screen, so only pause what actually leaves.
      const remaining = new Set(members(next));
      pauseMedia(members(active).filter(el => !remaining.has(el)));
    }
    active = next;
    if (scroll && scrollY > 0) scrollTo(instant);
    const entered = apply(true);
    // A panel opens with its folds open the first time; later visits keep whatever the viewer chose.
    for (const el of members(next)) {
      for (const d of [...(el.matches('details') ? [el] : []), ...el.querySelectorAll('details.fold')]) if (!opened.has(d)) { opened.add(d); d.open = true; }
    }
    // Timelines measure themselves on resize; only ask when something new appeared.
    if (entered.length) requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    document.getElementById('rail-status').textContent = next.label;
    return true;
  }
  // Shared workspace containers belong to several panels. Prefer the closest
  // explicit member so #inspection resolves to its own panel, not Watch.
  const panelOf = el => {
    for (let current = el; current; current = current.parentElement) {
      const def = defs.find(candidate => members(candidate).includes(current));
      if (def) return def;
    }
    return null;
  };
  const fromHash = () => {
    const name = decode(location.hash.slice(1));
    if (!name) return false;
    if (defs.some(def => def.key === name)) { const ok = show(name, { scroll: false }); if (ok) scrollTo(instant); return ok; }
    const target = id(name);
    const def = target && panelOf(target);
    if (!def || !show(def.key, { scroll: false })) return false;
    target.scrollIntoView({ behavior: 'instant', block: 'start' });
    return true;
  };
  const refresh = () => {
    if (pending) {
      const name = decode(pending);
      const def = defs.find(d => d.key === name) || (id(name) && panelOf(id(name)));
      if (def && available(def)) { pending = ''; show(def.key, { scroll: false }); if (id(name) && !defs.some(d => d.key === name)) id(name).scrollIntoView({ behavior: 'instant', block: 'start' }); }
    }
    if (!chosen || !active || !available(active)) {
      const next = defs.find(available) || null;
      if (active && next !== active) pauseMedia(members(active));
      active = next;
    }
    const hadAvailable = wasAvailable.size > 0;
    const newlyAvailable = [];
    for (const def of defs) {
      const ok = available(def);
      if (ok && !wasAvailable.has(def.key)) newlyAvailable.push(def);
      if (ok) wasAvailable.add(def.key); else wasAvailable.delete(def.key);
    }
    if (hadAvailable && follow[here] && newlyAvailable.length) {
      // A step that appears after the page loaded (e.g. the upload flow) takes over the view.
      // A saved summary may arrive alongside the clips; keep the evidence gallery in front.
      const next = defs.find(def => def.key === 'clips' && available(def)) || newlyAvailable.at(-1);
      show(next.key);
    }
    apply();
  };

  const init = () => {
    const root = $('main') || document.body;
    let frame = 0;
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(refresh); };
    // Pages re-render parts of themselves constantly (hover text, timelines); react only to changes that can affect panels.
    new MutationObserver(records => {
      if (records.some(r => r.type === 'attributes' || r.target === root || known.has(r.target))) schedule();
    }).observe(root, { attributes: true, attributeFilter: ['hidden'], subtree: true, childList: true });
    wide.addEventListener('change', schedule);

    document.addEventListener('click', event => {
      if (getSelection()?.toString()) return;
      for (const [selector, key] of jumps[here] || []) {
        if (!event.target.closest(selector) || active?.key === key) continue;
        // The page may still be rendering the target panel (e.g. a newly chosen episode).
        const start = nav;
        let tries = 0;
        const attempt = () => { if (nav !== start) return; if (!show(key) && ++tries < 8) setTimeout(attempt, 150); };
        setTimeout(attempt, 0);
        return;
      }
    });
    addEventListener('hashchange', () => { pending = ''; fromHash(); });
    document.addEventListener('keydown', event => {
      if (!wide.matches || event.repeat || event.defaultPrevented || event.isComposing || event.metaKey || event.ctrlKey || event.altKey || !/^[1-9]$/.test(event.key)) return;
      if (event.target.closest?.('input, textarea, select, [contenteditable], [role=textbox], [role=slider], [role=spinbutton]')) return;
      const visible = defs.filter(available);
      if (visible[event.key - 1]) { event.preventDefault(); show(visible[event.key - 1].key); }
    });

    // The cases page draws long storyline names on top of the event bars; show "Case N" and keep the full name on hover.
    const stack = id('manualEventsStack');
    if (stack && here === '/cases/') {
      const shorten = () => {
        for (const label of stack.querySelectorAll('.manual-event-lane-label:not([data-short])')) {
          const full = label.textContent, at = full.indexOf(':');
          label.dataset.short = '1';
          label.title = full;
          label.textContent = at > 0 ? full.slice(0, at) : full.replace(' storyline', '');
        }
        for (const lane of stack.querySelectorAll('.manual-event-lane')) {
          const lefts = [...lane.querySelectorAll('.manual-event-block')].map(b => parseFloat(b.style.left));
          lane.querySelector('.manual-event-lane-label')?.classList.toggle('at-end', lefts.some(l => l < 10) && !lefts.some(l => l > 88));
        }
      };
      new MutationObserver(shorten).observe(stack, { childList: true });
      shorten();
    }

    pending = location.hash.slice(1);
    refresh();
    if (fromHash()) pending = '';
    document.documentElement.classList.add('shell-ready');
    // Content that renders after load may satisfy a deep link or fill the first panel; then drop panels that never appear.
    setTimeout(() => { settled = true; refresh(); }, 1500);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
