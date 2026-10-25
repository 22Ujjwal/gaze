import { createHmac, timingSafeEqual } from 'node:crypto';
import { get, del, put } from '@vercel/blob';
import { handleUpload } from '@vercel/blob/client';

export function verify(token, secret, scope, now = Date.now() / 1000) {
  try {
    const [body, signature, extra] = token.split('.');
    if (extra || !/^[a-f0-9]{64}$/.test(signature)) return null;
    const expected = createHmac('sha256', secret).update(body).digest();
    if (!timingSafeEqual(expected, Buffer.from(signature, 'hex'))) return null;
    const value = JSON.parse(Buffer.from(body, 'base64url').toString('utf8'));
    return value.scope === scope && value.exp > now ? value : null;
  } catch { return null; }
}

export function authorizeUpload(req, pathname, token, secret, allowedOrigins) {
  const origin = req.headers.origin;
  const host = req.headers.host;
  if (!allowedOrigins.some(value => value === origin && new URL(value).host === host)
      || req.headers['sec-fetch-site'] === 'cross-site') throw new Error('Unauthorized upload');
  const cookies = Object.fromEntries((req.headers.cookie || '').split(';').map(item => {
    const i = item.indexOf('='); return [item.slice(0, i).trim(), item.slice(i + 1)];
  }));
  const session = verify(cookies.argon_session, secret, 'session');
  const grant = verify(token, secret, 'upload');
  if (!session || !grant || grant.owner !== session.owner || grant.pathname !== pathname
      || !/^[a-f0-9]{32}$/.test(grant.job_id)
      || !Number.isInteger(grant.size_bytes) || grant.size_bytes < 1 || grant.size_bytes > 2 * 1024 * 1024 * 1024
      || pathname !== `hosted/uploads/${grant.job_id}/source${pathname.slice(pathname.lastIndexOf('.'))}`) {
    throw new Error('Unauthorized upload');
  }
  return grant;
}

async function readRecord(path) {
  const result = await get(path, { access: 'private', useCache: false });
  return result ? JSON.parse(await new Response(result.stream).text()) : null;
}

export async function cleanupLateUpload({ blob, tokenPayload }, { read = readRecord, remove = del, create = put } = {}) {
  const grant = JSON.parse(tokenPayload || '{}');
  if (!/^[a-f0-9]{32}$/.test(grant.job_id) || grant.pathname !== blob.pathname
      || !blob.pathname.startsWith(`hosted/uploads/${grant.job_id}/source.`)) {
    throw new Error('Invalid completion scope');
  }
  // handleUpload verifies the provider callback before invoking this function.
  // Completion may arrive after cancellation deleted an unfinished upload.
  const prefix = `hosted/jobs/${grant.job_id}/`;
  const terminal = await read(prefix + 'terminal.json');
  const meta = terminal ? await read(prefix + 'request.json') : null;
  // A completed visual workflow retains its source and derived evidence until
  // the owner deletes it. A delayed Blob callback must not remove that source.
  const retentionEnded = meta?.workflow !== 'parallel_inspection'
    || terminal?.status === 'cancelled'
    || Boolean(await read(prefix + 'workflow/media-delete-requested.json'));
  if (terminal && retentionEnded) {
    await remove(blob.pathname);
    await create(`hosted/jobs/${grant.job_id}/late-upload-cleanup/${Date.now()}.json`,
      JSON.stringify({ api_accepted: true, at: Date.now() / 1000 }),
      { access: 'private', contentType: 'application/json', addRandomSuffix: true });
  }
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST required.' });
  const secret = process.env.ARGON_SESSION_SECRET;
  if (!secret) return res.status(503).json({ error: 'Hosted jobs are not configured.' });
  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
    const allowed = [process.env.ARGON_ALLOWED_ORIGIN || 'https://argon-hospital.vercel.app'];
    if (process.env.VERCEL_URL) allowed.push(`https://${process.env.VERCEL_URL}`);
    const result = await handleUpload({
      request: req, body,
      onBeforeGenerateToken: async (pathname, clientPayload) => {
        const grant = authorizeUpload(req, pathname, clientPayload, secret, allowed);
        const prefix = `hosted/jobs/${grant.job_id}/`;
        const meta = await readRecord(prefix + 'request.json');
        if (!meta || meta.owner !== grant.owner || meta.upload_path !== pathname
            || meta.size_bytes !== grant.size_bytes || meta.mime_type !== grant.mime_type
            || await readRecord(prefix + 'terminal.json') || await readRecord(prefix + 'transfer-claim.json')
            || await readRecord(prefix + 'worker-requested.json')) {
          throw new Error('Upload is no longer permitted');
        }
        const aliases = { 'video/mov': ['video/quicktime'], 'video/mpg': ['video/mpeg'] };
        return { allowedContentTypes: [grant.mime_type, ...(aliases[grant.mime_type] || [])], maximumSizeInBytes: grant.size_bytes,
          validUntil: Math.floor(grant.exp * 1000), addRandomSuffix: false,
          allowOverwrite: false, cacheControlMaxAge: 60,
          tokenPayload: JSON.stringify({ job_id: grant.job_id, pathname }) };
      },
      onUploadCompleted: cleanupLateUpload,
    });
    return res.status(200).json(result);
  } catch {
    return res.status(403).json({ error: 'Upload authorization failed. Unlock the demo and reserve a fresh job.' });
  }
}
