/* The public catalog contains only reviewed specification metadata. */
(() => {
  'use strict';
  const statusLabels = { implemented: 'Implemented', partial: 'Partial', 'local-only': 'Local-only', planned: 'Planned' };
  const search = document.getElementById('feature-search');
  const category = document.getElementById('feature-category');
  const status = document.getElementById('feature-status');
  const rows = document.getElementById('feature-rows');
  const reset = document.getElementById('reset-filters');
  let features = [];

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function sourceLink(source) {
    const url = new URL(source.url);
    if (url.protocol !== 'https:' || !['github.com', 'ai.google.dev', 'arxiv.org'].includes(url.hostname)) {
      throw new Error('Unexpected source URL');
    }
    const link = element('a', 'feature-source', `${source.label} ↗`);
    link.href = url.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  function render() {
    const terms = search.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const shown = features.filter(feature => {
      const text = [feature.id, feature.title, feature.category, feature.summary, feature.acceptance].join(' ').toLocaleLowerCase();
      return (!category.value || feature.category === category.value) &&
        (!status.value || feature.status === status.value) && terms.every(term => text.includes(term));
    });
    const fragment = document.createDocumentFragment();
    for (const feature of shown) {
      const row = element('tr');
      row.id = feature.id;
      const identity = element('td');
      identity.append(element('span', 'feature-id', feature.id), element('p', 'feature-title', feature.title), element('p', 'feature-category', feature.category));
      const state = element('td');
      state.append(element('span', `state state-${feature.status}`, statusLabels[feature.status]));
      const scope = element('td');
      scope.append(element('p', 'feature-summary', feature.summary));
      const check = element('details', 'feature-check');
      const gist = String(feature.acceptance || '').split(/\s+/).slice(0, 7).join(' ').replace(/[.,;:]+$/, '');
      const checkSummary = element('summary', '', '');
      checkSummary.append(element('span', 't', 'Acceptance check'), element('span', 'peek', gist ? `${gist}…` : ''));
      check.append(checkSummary, element('p', '', feature.acceptance));
      scope.append(check);
      const sources = element('td');
      feature.sources.forEach(source => sources.append(sourceLink(source)));
      row.append(identity, state, scope, sources);
      fragment.append(row);
    }
    rows.replaceChildren(fragment);
    document.getElementById('feature-count').textContent = `${shown.length} of ${features.length} specifications · Reviewed 25 October 2026`;
    document.getElementById('empty-state').hidden = shown.length !== 0;
  }

  async function load() {
    try {
      const response = await fetch('features.json', { cache: 'no-cache' });
      if (!response.ok) throw new Error('Catalog unavailable');
      const data = await response.json();
      if (data.schema_version !== 1 || !Array.isArray(data.features) || data.features.length !== 57) throw new Error('Invalid catalog');
      const ids = new Set();
      for (const feature of data.features) {
        if (!/^[DTAVEX]\d+$/.test(feature.id) || ids.has(feature.id) || !Object.hasOwn(statusLabels, feature.status) ||
          !['title', 'category', 'summary', 'acceptance'].every(key => typeof feature[key] === 'string' && feature[key].length) ||
          !Array.isArray(feature.sources) || !feature.sources.length) throw new Error('Invalid feature');
        ids.add(feature.id);
        feature.sources.forEach(sourceLink);
      }
      features = data.features;
      for (const name of [...new Set(features.map(feature => feature.category))]) {
        const option = element('option', '', name);
        option.value = name;
        category.append(option);
      }
      for (const name of Object.keys(statusLabels)) {
        const slot = typeof document.querySelector === 'function' ? document.querySelector(`[data-count="${name}"]`) : null;
        if (slot) slot.textContent = String(features.filter(feature => feature.status === name).length);
      }
      [search, category, status, reset].forEach(control => { control.disabled = false; });
      render();
      if (/^#[DTAVEX]\d+$/.test(window.location.hash)) {
        document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
      }
    } catch {
      document.getElementById('catalog-error').hidden = false;
      document.getElementById('feature-count').textContent = 'Feature catalog unavailable';
    }
  }

  document.getElementById('feature-filters').addEventListener('submit', event => event.preventDefault());
  search.addEventListener('input', render);
  category.addEventListener('change', render);
  status.addEventListener('change', render);
  reset.addEventListener('click', () => { search.value = ''; category.value = ''; status.value = ''; render(); search.focus(); });
  load();
})();
