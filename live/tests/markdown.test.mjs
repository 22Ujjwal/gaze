import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
import { renderAnalysis } from '../assets/state.mjs';

function render(markdown, options) {
  const dom = new JSDOM('<main><article id="answer"></article></main>', { url: 'http://127.0.0.1:8098/live/' });
  const answer = dom.window.document.querySelector('#answer');
  renderAnalysis(answer, markdown, options);
  return { dom, answer };
}

test('model headings, lists and emphasis become readable semantic markup', () => {
  const { dom, answer } = render('# Summary\n\n**Observed:** a moving object.\n\n## Events\n\n1. **00:10** — first event\n2. _00:20_ — second event\n\n- uncertain detail\n- more context', { durationSeconds: 30, onTimestamp() {} });
  assert.equal(answer.querySelector('h1').textContent, 'Summary');
  assert.equal(answer.querySelector('h2').textContent, 'Events');
  assert.equal(answer.querySelectorAll('ol > li').length, 2);
  assert.equal(answer.querySelectorAll('ul > li').length, 2);
  assert.equal(answer.querySelector('strong').textContent, 'Observed:');
  assert.equal(answer.querySelectorAll('button.timestamp').length, 2);
  assert.equal(answer.textContent.includes('**Observed:**'), false);
  dom.window.close();
});

test('only valid source timestamps receive seek callbacks; code and links stay intact', () => {
  const calls = [];
  const { dom, answer } = render('At **00:12**, then 02:30. Invalid: 12:99 and 20:00.\n\n`00:15` and [00:20](https://example.com/evidence).\n\n```text\n00:25\n```', { durationSeconds: 180, onTimestamp: seconds => calls.push(seconds) });
  const buttons = answer.querySelectorAll('button.timestamp');
  assert.equal(buttons.length, 2);
  buttons.forEach(button => button.click());
  assert.deepEqual(calls, [12, 150]);
  assert.equal(answer.querySelector('code button, pre button, a button'), null);
  assert.equal(answer.querySelector('a').href, 'https://example.com/evidence');
  assert.equal(answer.querySelector('a').rel, 'noopener noreferrer');
  assert.equal(answer.querySelector('a').target, '_blank');
  dom.window.close();
});

test('active HTML, event handlers, embedded images and unsafe URLs never survive', () => {
  const input = [
    '# Safe heading',
    '<script>window.pwned = true</script>',
    '<img src="https://example.com/track" onerror="window.pwned=true">',
    '![tracking image](https://example.com/track.png)',
    '<svg onload="window.pwned=true"><a href="javascript:alert(1)">SVG</a></svg>',
    '<iframe srcdoc="<script>alert(1)</script>"></iframe>',
    '<style>body{display:none}</style>',
    '<form><input autofocus onfocus="alert(1)"></form>',
    '<p onclick="alert(1)" style="display:none" id="clobber" data-secret="x">Readable content</p>',
    '[javascript](javascript:alert%281%29)',
    '<a href="jav&#x61;script:alert(1)">encoded protocol</a>',
    '[data](data:text/html,test)',
    '[file](file:///etc/passwd)',
    '[relative](/api/jobs)',
    '[credentials](https://user:password@example.com/)',
    '[safe](https://example.com/evidence)',
  ].join('\n\n');
  const { dom, answer } = render(input, { durationSeconds: 60, onTimestamp() {} });
  assert.equal(answer.querySelector('script,style,img,svg,math,iframe,form,input,object'), null);
  for (const element of answer.querySelectorAll('*')) {
    assert.equal([...element.attributes].some(attribute => /^on|^(style|id|data-secret)$/i.test(attribute.name)), false);
  }
  const links = [...answer.querySelectorAll('a')];
  assert.equal(links.length, 1);
  assert.equal(links[0].href, 'https://example.com/evidence');
  assert.ok(answer.textContent.includes('Readable content'));
  assert.equal(dom.window.pwned, undefined);
  dom.window.close();
});

test('without source timing the Markdown stays readable and no seek controls are invented', () => {
  const { dom, answer } = render('## Finding\n\nAt 00:12, something happened.', { onTimestamp() {} });
  assert.equal(answer.querySelector('h2').textContent, 'Finding');
  assert.equal(answer.querySelector('button'), null);
  dom.window.close();
});

test('report timestamps seek to fractional source boundaries without truncation', () => {
  const calls = [];
  const { dom, answer } = render('The final interval ends at **03:38.87**. Outside source: 03:38.88.', {
    durationSeconds: 218.87, onTimestamp: seconds => calls.push(seconds),
  });
  const buttons = answer.querySelectorAll('button.timestamp');
  assert.equal(buttons.length, 1);
  buttons[0].click();
  assert.deepEqual(calls, [218.87]);
  assert.equal(buttons[0].textContent, '03:38.87');
  dom.window.close();
});

test('long-video Markdown links minutes and hours without linking malformed or out-of-range times', () => {
  const calls = [];
  const { dom, answer } = render('At **100:00**, then 126:05 or 02:06:05. Invalid: 126:60, 01:126:05, 01:02:03:04. Beyond source: 126:06.', {
    durationSeconds: 7565.761, onTimestamp: seconds => calls.push(seconds),
  });
  const buttons = [...answer.querySelectorAll('button.timestamp')];
  assert.deepEqual(buttons.map(button => button.textContent), ['100:00', '126:05', '02:06:05']);
  buttons.forEach(button => button.click());
  assert.deepEqual(calls, [6000, 7565, 7565]);
  dom.window.close();
});

test('vendored runtime modules match the exact pinned package distributions', () => {
  for (const [published, installed] of [
    ['../assets/marked.esm.js', '../node_modules/marked/lib/marked.esm.js'],
    ['../assets/purify.es.mjs', '../node_modules/dompurify/dist/purify.es.mjs'],
  ]) assert.deepEqual(readFileSync(new URL(published, import.meta.url)), readFileSync(new URL(installed, import.meta.url)));
});
