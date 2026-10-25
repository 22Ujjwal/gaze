/** Offline catalog contract and filter behavior; no provider or browser network calls. */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import vm from 'node:vm';

const root = fileURLToPath(new URL('../../', import.meta.url));
const read = name => readFileSync(path.join(root, name), 'utf8');
const catalog = JSON.parse(read('web/features/features.json'));
const script = read('web/features/app.js');
const html = read('web/features/index.html');
const spec = read('docs/TRACER_PARITY.md');
const statuses = ['implemented', 'partial', 'local-only', 'planned'];
const plain = value => value.replace(/\[([^\]]+)\]\[[^\]]+\]/g, '$1')
  .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replaceAll('`', '').trim();

// A small DOM double exercises the actual app, not a second filter implementation.
class Element {
  constructor(tag = 'div') {
    this.tag = tag;
    this.children = [];
    this.events = {};
    this.value = '';
    this.hidden = false;
    this.disabled = true;
    this.textContent = '';
  }
  append(...items) { this.children.push(...items.flatMap(item => item.tag === 'fragment' ? item.children : [item])); }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  addEventListener(event, fn) { this.events[event] = fn; }
  focus() { this.focused = true; }
  scrollIntoView() { this.scrolled = true; }
}

async function load({ payload = catalog, ok = true, hash = '' } = {}) {
  const ids = new Map();
  const get = id => {
    // Dynamically rendered rows must also be addressable by fragment ID.
    const row = ids.get('feature-rows')?.children.find(node => node.id === id);
    if (row) return row;
    if (!ids.has(id)) ids.set(id, new Element());
    return ids.get(id);
  };
  const document = {
    getElementById: get,
    createElement: tag => new Element(tag),
    createDocumentFragment: () => new Element('fragment'),
  };
  vm.runInNewContext(script, {
    document, window: { location: { hash } }, URL,
    fetch: async () => ({ ok, json: async () => payload }),
  });
  await new Promise(resolve => setImmediate(resolve));
  return get;
}

function change(get, id, value, event = 'change') {
  get(id).value = value;
  get(id).events[event]();
}

function rowIds(get) { return get('feature-rows').children.map(row => row.id); }

test('all 57 specifications retain their original acceptance checks', () => {
  assert.equal(catalog.schema_version, 1);
  const rows = [...spec.matchAll(/^\| ([DTAVEX]\d+) \| (.+)$/gm)].map(match => {
    const cells = match[2].split('|').map(cell => cell.trim());
    return [match[1], plain(cells[2])];
  });
  assert.equal(rows.length, 57);
  assert.equal(catalog.features.length, 57);
  assert.deepEqual(new Map(catalog.features.map(feature => [feature.id, feature.acceptance])), new Map(rows));
  assert.deepEqual(Object.keys(catalog.status_definitions), statuses);
  for (const feature of catalog.features) {
    assert.ok(statuses.includes(feature.status), feature.id);
    for (const field of ['title', 'category', 'summary', 'acceptance']) assert.ok(typeof feature[field] === 'string' && feature[field].length, `${feature.id}.${field}`);
    assert.ok(feature.sources.length, feature.id);
    for (const source of feature.sources) {
      const url = new URL(source.url);
      assert.equal(url.protocol, 'https:');
      assert.ok(['github.com', 'ai.google.dev', 'arxiv.org'].includes(url.hostname));
      if (url.pathname.startsWith('/zanedurante/')) assert.ok(url.pathname.includes(catalog.upstream_revision));
      if (url.pathname.startsWith('/Ali-Maq/argon-hospital/blob/')) {
        assert.ok(url.pathname.startsWith('/Ali-Maq/argon-hospital/blob/main/'), source.url);
        assert.ok(existsSync(path.join(root, url.pathname.split('/blob/main/')[1])), source.url);
      }
    }
  }
  for (const status of statuses) assert.ok(html.includes(`<option value="${status}">`), status);
});

test('public subsets do not silently become full TRACER coverage', () => {
  const byId = Object.fromEntries(catalog.features.map(feature => [feature.id, feature]));
  for (const id of ['V1', 'V2', 'V3', 'X5', 'X7']) assert.equal(byId[id].status, 'partial', id);
  assert.equal(byId.X2.status, 'implemented');
  assert.match(byId.V1.summary, /Dual-camera.*not validated/);
  assert.match(byId.V2.summary, /Label toggles, rolling-window curves.*not exposed/);
  assert.match(byId.V3.summary, /No medication lanes.*RASS/);
  assert.match(byId.X5.summary, /No unattended cleanup sweep or long-recording validation/);
  assert.match(byId.X7.summary, /6-second synthetic.*2,551/);
});

test('initial catalog, component filter and new partial filter render expected rows', async () => {
  const get = await load();
  assert.equal(rowIds(get).length, 57);
  assert.equal(get('feature-search').disabled, false);
  change(get, 'feature-status', 'partial');
  assert.deepEqual(rowIds(get), ['V1', 'V2', 'V3', 'X5', 'X7']);
  change(get, 'feature-category', 'Viewer');
  assert.deepEqual(rowIds(get), ['V1', 'V2', 'V3']);
  assert.match(get('feature-count').textContent, /^3 of 57 specifications/);
});

test('text search, no matches and reset preserve useful controls', async () => {
  const get = await load();
  change(get, 'feature-search', 'T11', 'input');
  assert.deepEqual(rowIds(get), ['T11']);
  change(get, 'feature-search', 'no-such-feature-9876', 'input');
  assert.equal(rowIds(get).length, 0);
  assert.equal(get('empty-state').hidden, false);
  get('reset-filters').events.click();
  assert.equal(rowIds(get).length, 57);
  assert.equal(get('empty-state').hidden, true);
  assert.equal(get('feature-search').focused, true);
});

test('direct feature links scroll after asynchronous rendering', async () => {
  const get = await load({ hash: '#X7' });
  assert.equal(get('X7').scrolled, true);
});

test('fetch failure and malformed or unsafe catalogs leave controls disabled', async () => {
  const cases = [{ ok: false }];
  for (const mutate of [
    value => value.features.pop(),
    value => { value.features[0].status = 'everything-complete'; },
    value => { value.features[0].sources[0].url = 'javascript:alert(1)'; },
    value => { value.features[1].id = value.features[0].id; },
  ]) {
    const payload = structuredClone(catalog);
    mutate(payload);
    cases.push({ payload });
  }
  for (const options of cases) {
    const get = await load(options);
    assert.equal(get('catalog-error').hidden, false);
    assert.equal(get('feature-search').disabled, true);
    assert.equal(get('feature-count').textContent, 'Feature catalog unavailable');
    assert.equal(rowIds(get).length, 0);
  }
});
