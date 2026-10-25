import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanupLabel, counter, isTerminal, resultWarnings, savedInput, timestampParts } from '../assets/state.mjs';

test('restored input retains the saved media kind and exact question, not form defaults', () => {
  assert.deepEqual(savedInput({ media_kind: 'synthetic', question: 'Describe the moving color bars.' }), {
    media_kind: 'synthetic', question: 'Describe the moving color bars.',
  });
  assert.deepEqual(savedInput({ media_kind: 'fictional', question: null }), { media_kind: 'fictional', question: '' });
  assert.equal(savedInput({ media_kind: 'synthetic' }), null);
  assert.equal(savedInput(null), null);
  assert.equal(savedInput({ media_kind: 'unexpected', question: '' }), null);
});

test('timestamps preserve raw text and reject impossible or out-of-range times', () => {
  const text = '<script>alert(1)</script> At 00:12 and 2:30, then 12:99 or 20:00.';
  const parts = timestampParts(text, 219);
  assert.equal(parts.map(part => part.text).join(''), text);
  assert.deepEqual(parts.filter(part => 'seconds' in part).map(part => part.seconds), [12, 150]);
  assert.ok(parts[0].text.includes('<script>'));
  assert.deepEqual(timestampParts('00:12', undefined), [{ text: '00:12' }]);
});

test('hour timestamps and end boundaries use source seconds', () => {
  assert.deepEqual(timestampParts('01:02:03', 4000), [{ text: '01:02:03', seconds: 3723 }]);
  assert.deepEqual(timestampParts('03:39', 218.87), [{ text: '03:39' }]);
});

test('elapsed minutes above 99 and hour notation resolve to the same source time', () => {
  const text = 'At 100:00, then 126:05 or 02:06:05.';
  const parts = timestampParts(text, 7565);
  assert.equal(parts.map(part => part.text).join(''), text);
  assert.deepEqual(parts.filter(part => 'seconds' in part).map(part => part.seconds), [6000, 7565, 7565]);
  assert.deepEqual(timestampParts('126:05.761', 7565.761), [{ text: '126:05.761', seconds: 7565.761 }]);
  assert.deepEqual(timestampParts('126:05.762', 7565.761), [{ text: '126:05.762' }]);
  assert.deepEqual(timestampParts('100:00', 5999), [{ text: '100:00' }]);
});

test('malformed timestamps cannot produce partial seek links', () => {
  for (const text of ['126:60', '01:60:00', '01:126:05', '01:02:003', '01:02:03:04',
    '126:05.5.1', '1.126:05', '126:05x', 'case126:05']) {
    assert.deepEqual(timestampParts(text, 10800), [{ text }], text);
  }
  for (const duration of [undefined, NaN, Infinity, -1]) {
    assert.deepEqual(timestampParts('126:05', duration), [{ text: '126:05' }]);
  }
});

test('fractional timestamps retain their exact source position and bounds', () => {
  assert.deepEqual(timestampParts('03:38.87', 218.87), [{ text: '03:38.87', seconds: 218.87 }]);
  assert.deepEqual(timestampParts('03:38.88', 218.87), [{ text: '03:38.88' }]);
  assert.deepEqual(timestampParts('01:02:03.125', 4000), [{ text: '01:02:03.125', seconds: 3723.125 }]);
  assert.deepEqual(timestampParts('00:59.99', 60), [{ text: '00:59.99', seconds: 59.99 }]);
});

test('unknown token usage is never shown as zero', () => {
  for (const value of [undefined, null, NaN, -1, '0']) assert.equal(counter(value), 'Not reported');
  assert.equal(counter(0), '0');
  assert.equal(counter(24436), '24,436');
});

test('API acceptance does not imply independent deletion verification', () => {
  assert.equal(cleanupLabel({ attempted: true, api_accepted: true, deletion_verified: false }), 'Deletion accepted; not verified');
  assert.match(cleanupLabel({ attempted: true, error: 'failure' }), /failed/);
  assert.equal(cleanupLabel(null), 'Not reported');
});

test('incomplete and failed jobs remain explicit even when they contain analysis', () => {
  assert.equal(isTerminal('running'), false);
  for (const status of ['incomplete', 'failed', 'interrupted']) {
    assert.equal(isTerminal(status), true);
    assert.match(resultWarnings({ status, result: {} }).join(' '), /incomplete/);
  }
  assert.deepEqual(resultWarnings({ status: 'completed', result: {} }), []);
  assert.match(resultWarnings({ status: 'completed', result: { status: 'incomplete' } }).join(' '), /incomplete/);
  assert.equal(resultWarnings({ status: 'completed', result: { recording_errors: 1, file_cleanup: { error: 'failed' } } }).length, 2);
});
