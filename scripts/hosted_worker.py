"""Run an explicitly queued large recording through the hosted workflow locally.

The website remains the control and viewing surface. This operator process uses
exactly the same API routes, claims, prompts and validators. State and derived
media use private Blob by default, or an explicit local store. The original is
read from a verified local path. Credentials are never printed, and no job is
started without its queue marker.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from api.handler import COOKIE, JOB_ID, create_app, signed
from scripts.analyze_full_video import create_client as create_upload_client
from scripts.hosted_storage import BlobStore
from scripts.hosted_local_storage import LocalFileStore
from scripts.hosted_workflow import MAX_WORKER_SOURCE_BYTES
from scripts.prepare_video import sha256_file


def create_worker_client():
    # The original upload can take longer than a serverless request. Generation
    # and image calls still supply their own existing 60-second HTTP deadlines.
    client = create_upload_client()
    client.interactions.sdk_configuration.retry_config.strategy = 'none'
    return client


class VerifiedSource:
    """An operator-selected original; never accept a path from a remote job."""

    def __init__(self, path, sha256, size_bytes):
        self.path = Path(path).expanduser().resolve(strict=True)
        if not self.path.is_file() or not re.fullmatch(r'[a-f0-9]{64}', sha256):
            raise ValueError('Choose a regular source file and its expected SHA-256.')
        if type(size_bytes) is not int or not 0 < size_bytes <= MAX_WORKER_SOURCE_BYTES:
            raise ValueError('Worker source size is outside the two-GiB limit.')
        self.sha256, self.size_bytes = sha256, size_bytes
        if self.path.stat().st_size != size_bytes or sha256_file(self.path) != sha256:
            raise ValueError('Local source does not match the expected bytes and SHA-256.')
        self.fingerprint = self._fingerprint()

    def _fingerprint(self):
        stat = self.path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

    def validate_job(self, job, meta):
        if (not JOB_ID.fullmatch(job) or meta.get('execution') != 'external_worker'
                or meta.get('workflow') != 'parallel_inspection'
                or meta.get('size_bytes') != self.size_bytes
                or meta.get('source_sha256') != self.sha256
                or meta.get('suffix') != self.path.suffix.lower()
                or meta.get('upload_path') != f'hosted/uploads/{job}/source{self.path.suffix.lower()}'):
            raise ValueError('Queued job does not match this worker’s verified source.')

    def copy_to(self, destination, max_bytes):
        if max_bytes < self.size_bytes or self._fingerprint() != self.fingerprint:
            raise ValueError('Verified local source changed or exceeds the request limit.')
        destination = Path(destination)
        digest, count, created = hashlib.sha256(), 0, False
        # Copy into the request's private temporary directory. Never hard-link,
        # chmod or otherwise expose the original file to a writable destination.
        try:
            with self.path.open('rb') as source, destination.open('xb') as output:
                created = True
                os.chmod(destination, 0o600)
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    count += len(block)
                    if count > max_bytes:
                        raise ValueError('Source grew during transfer.')
                    digest.update(block)
                    output.write(block)
            if (count != self.size_bytes or digest.hexdigest() != self.sha256
                    or self._fingerprint() != self.fingerprint):
                raise ValueError('Source changed during transfer.')
        except Exception:
            if created:
                destination.unlink(missing_ok=True)
            raise
        return count


class LocalSourceStore(BlobStore):
    """Use the configured backing store plus one exact verified local original."""

    def __init__(self, source, job, meta, *, backing=None):
        source.validate_job(job, meta)
        self.source, self.upload_path = source, meta['upload_path']
        self.backing = backing or BlobStore()

    def get(self, path):
        return self.backing.get(path)

    def create(self, path, value):
        return self.backing.create(path, value)

    def paths(self, prefix):
        return self.backing.paths(prefix)

    def download(self, path, destination, max_bytes):
        if path == self.upload_path:
            return self.source.copy_to(destination, max_bytes)
        return self.backing.download(path, destination, max_bytes)

    def put_file(self, path, source, content_type):
        return self.backing.put_file(path, source, content_type)

    def read_range(self, path, start, end):
        return self.backing.read_range(path, start, end)

    def delete(self, path):
        # Cleanup can delete the logical source object. It must never delete the
        # operator's original, which was never placed in Blob by this worker.
        return self.backing.delete(path)


def queued_job(store, source, requested_job=None):
    claims = sorted(store.paths('hosted/account/claims/'))
    if not claims:
        return None
    claim = store.get(claims[-1]) or {}
    job = claim.get('job_id', '')
    if not JOB_ID.fullmatch(job) or (requested_job and job != requested_job):
        return None
    prefix = f'hosted/jobs/{job}/'
    if store.get(prefix+'released.json') or not store.get(prefix+'worker-requested.json'):
        return None
    meta = store.get(prefix+'request.json') or {}
    source.validate_job(job, meta)
    return job, meta


def worker_request(app, job, meta, method, suffix=''):
    """Reuse owner authentication and the existing cross-process operation lock."""
    origin = app.config['ORIGIN']
    owner, expires = meta['owner'], time.time() + 3600
    secret = app.config['SECRET']
    session = signed({'scope': 'session', 'owner': owner, 'exp': expires}, secret)
    token = signed({'scope': 'job', 'job_id': job, 'owner': owner, 'exp': expires}, secret)
    with app.test_client() as client:
        client.set_cookie(COOKIE, session, domain=urlsplit(origin).hostname,
                          secure=app.config.get('COOKIE_SECURE', True), httponly=True)
        response = client.open(f'/api/hosted/jobs/{job}{suffix}', method=method,
            base_url=origin, headers={'Origin': origin, 'X-Argon-Job-Token': token})
        payload = response.get_json(silent=True)
        if response.status_code not in {200, 202} or not isinstance(payload, dict):
            # Do not include response bodies that could contain provider details.
            raise RuntimeError(f'Worker request stopped with HTTP {response.status_code}; saved state is preserved.')
        return payload


def save_snapshot(folder, number, payload):
    path = folder/f'state-{number:05d}.json'
    with path.open('x', encoding='utf-8') as output:
        os.chmod(path, 0o600)
        json.dump(payload, output, indent=2)
        output.write('\n')


def run_job(source, store, job, meta, out, *, poll_seconds=3, app_factory=create_app,
            app_kwargs=None, max_steps=None):
    source.validate_job(job, meta)
    prefix = f'hosted/jobs/{job}/'
    if not store.get(prefix+'worker-requested.json'):
        raise ValueError('Browser has not queued this job.')
    local = LocalSourceStore(source, job, meta, backing=store)
    kwargs = dict(app_kwargs or {})
    kwargs.setdefault('client_factory', create_worker_client)
    config = {**kwargs.pop('config', {}), 'EXECUTE_WORKER_JOBS': True}
    if config.get('COOKIE_SECURE') is False:
        config.setdefault('LOCAL_SOURCE', {'filename': source.path.name,
            'sha256': source.sha256, 'size_bytes': source.size_bytes})
    app = app_factory(store=local, config=config, **kwargs)
    if not app.config['SECRET'] or not app.config['ACCESS']:
        raise ValueError('Worker needs the configured demo session secret and access code.')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    store.create(prefix+'worker-started.json', {'at': time.time(), 'execution': 'external_worker',
        'source_sha256': source.sha256, 'verified_size_bytes': source.size_bytes})
    started = bool(store.get(prefix+'upload.json') or store.get(prefix+'terminal.json'))
    number = 0
    while max_steps is None or number < max_steps:
        # Only the worker executes cancellation. The website records intent so it
        # cannot cancel provider operations concurrently with a local step.
        if store.get(prefix+'worker-cancel-requested.json'):
            method, suffix = 'DELETE', ''
        elif not started:
            method, suffix = 'POST', '/start'
        else:
            method, suffix = 'GET', ''
        result = worker_request(app, job, meta, method, suffix)
        started = True
        save_snapshot(out, number, result)
        print(json.dumps({'job_id': job, 'status': result.get('status'),
            'stage': result.get('stage'), 'artifacts': len(result.get('artifacts') or []),
            'usage': result.get('usage'), 'released': result.get('released')}), flush=True)
        if result.get('recovery_required'):
            raise RuntimeError('Worker stopped for operator recovery; no request was resubmitted.')
        pending_delete = (store.get(prefix+'worker-cancel-requested.json')
                          and not store.get(prefix+'workflow/media-deleted.json'))
        if result.get('released') and not pending_delete:
            return result
        number += 1
        if max_steps is None or number < max_steps:
            time.sleep(poll_seconds)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--size-bytes', type=int, required=True)
    parser.add_argument('--job', help='Process only this exact job ID, if known.')
    parser.add_argument('--out', type=Path, required=True, help='New private directory for immutable progress snapshots.')
    parser.add_argument('--poll-seconds', type=float, default=3)
    parser.add_argument('--wait-seconds', type=float, default=900)
    parser.add_argument('--store-dir', type=Path, help='Explicit local state/media store instead of private Blob.')
    parser.add_argument('--origin', help='Local demo origin, for example http://127.0.0.1:8100.')
    args = parser.parse_args(argv)
    if args.job and not JOB_ID.fullmatch(args.job):
        parser.error('--job must be a hosted job ID.')
    if not 1 <= args.poll_seconds <= 60 or not 0 <= args.wait_seconds <= 86400:
        parser.error('Use poll seconds 1–60 and wait seconds 0–86400.')
    if args.origin:
        origin = urlsplit(args.origin)
        if (not args.store_dir or origin.scheme != 'http' or origin.hostname not in {'localhost', '127.0.0.1'}
                or origin.username or origin.password or origin.path or origin.query or origin.fragment):
            parser.error('--origin requires --store-dir and a plain loopback HTTP origin.')
    source = VerifiedSource(args.source, args.sha256, args.size_bytes)
    store = LocalFileStore(args.store_dir) if args.store_dir else BlobStore()
    deadline = time.monotonic()+args.wait_seconds
    print(json.dumps({'status': 'waiting_for_browser_job', 'size_bytes': source.size_bytes,
                      'source_sha256': source.sha256}), flush=True)
    while True:
        job = queued_job(store, source, args.job)
        if job:
            settings = {'ORIGIN': args.origin, 'COOKIE_SECURE': False} if args.origin else {}
            run_job(source, store, *job, args.out, poll_seconds=args.poll_seconds,
                    app_kwargs={'config': settings})
            return 0
        if time.monotonic() >= deadline:
            raise TimeoutError('No matching queued browser job. No model request was made.')
        time.sleep(args.poll_seconds)


if __name__ == '__main__':
    raise SystemExit(main())
