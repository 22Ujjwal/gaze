import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { authorizeUpload, verify, cleanupLateUpload } from '../api/upload-token.mjs';

const secret = 'long-private-test-secret';
const origin = 'https://argon-hospital.vercel.app';
const job = 'a'.repeat(32);
const path = `hosted/uploads/${job}/source.mp4`;
const sign = value => {
  const body = Buffer.from(JSON.stringify(value)).toString('base64url');
  return `${body}.${createHmac('sha256', secret).update(body).digest('hex')}`;
};
const session = sign({ scope: 'session', owner: 'me', exp: Date.now() / 1000 + 60 });
const grant = sign({ scope: 'upload', owner: 'me', exp: Date.now() / 1000 + 60,
  job_id: job, pathname: path, mime_type: 'video/mp4', size_bytes: 200 });
const request = { headers: { origin, host: 'argon-hospital.vercel.app', cookie: `argon_session=${session}` } };

test('signed upload is constrained to the reserved path and session', () => {
  assert.equal(authorizeUpload(request, path, grant, secret, [origin]).size_bytes, 200);
  assert.throws(() => authorizeUpload(request, 'another/path.mp4', grant, secret, [origin]));
  assert.throws(() => authorizeUpload({ headers: { ...request.headers, cookie: '' } }, path, grant, secret, [origin]));
  assert.throws(() => authorizeUpload({ headers: { ...request.headers, origin: 'https://evil.example' } }, path, grant, secret, [origin]));
});

test('tampered, expired and differently scoped tokens are rejected', () => {
  assert.equal(verify(grant + 'a', secret, 'upload'), null);
  assert.equal(verify(session, secret, 'upload'), null);
  assert.equal(verify(sign({ scope: 'upload', exp: 1 }), secret, 'upload'), null);
});

test('late completion after cancellation removes the recreated source', async () => {
  const removed = [], records = [];
  const event = { blob: { pathname: path }, tokenPayload: JSON.stringify({ job_id: job, pathname: path }) };
  await cleanupLateUpload(event, { read: async () => ({ status: 'cancelled' }),
    remove: async p => removed.push(p), create: async p => records.push(p) });
  assert.deepEqual(removed, [path]);
  assert.equal(records.length, 1);
  removed.length = 0;
  await cleanupLateUpload(event, { read: async () => null, remove: async p => removed.push(p) });
  assert.equal(removed.length, 0);
  await assert.rejects(cleanupLateUpload({ ...event, blob: { pathname: 'another/source.mp4' } }));
});

test('late completion preserves a completed workflow until its owner requests deletion', async () => {
  const event = { blob: { pathname: path }, tokenPayload: JSON.stringify({ job_id: job, pathname: path }) };
  const removed = [];
  let requested = false;
  const read = async p => p.endsWith('/terminal.json') ? { status: 'completed' }
    : p.endsWith('/request.json') ? { workflow: 'parallel_inspection' }
    : requested ? { at: 1 } : null;
  const dependencies = { read, remove: async p => removed.push(p), create: async () => {} };
  await cleanupLateUpload(event, dependencies);
  assert.deepEqual(removed, []);
  requested = true;
  await cleanupLateUpload(event, dependencies);
  assert.deepEqual(removed, [path]);
});

test('large source grants remain exact and capped at two GiB', () => {
  const large = size => sign({ scope: 'upload', owner: 'me', exp: Date.now() / 1000 + 60,
    job_id: job, pathname: path, mime_type: 'video/mp4', size_bytes: size });
  assert.equal(authorizeUpload(request, path, large(1_303_464_776), secret, [origin]).size_bytes, 1_303_464_776);
  assert.equal(authorizeUpload(request, path, large(2 * 1024 ** 3), secret, [origin]).size_bytes, 2 * 1024 ** 3);
  assert.throws(() => authorizeUpload(request, path, large(2 * 1024 ** 3 + 1), secret, [origin]));
});
