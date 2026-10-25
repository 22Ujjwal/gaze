"""Fork a released, format-invalid whole-video run without another model call.

The original is immutable. A new job reuses only its completed provider output;
the normal worker then extracts and analyzes clips. No provider resource IDs or
submission claims are inherited. Dry-run validation is the default.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from api.handler import COOKIE, JOB_ID, create_app, signed
from scripts.export_case_inspection import usage
from scripts.hosted_local_storage import LocalFileStore
from scripts.hosted_worker import VerifiedSource
from scripts.hosted_workflow import Workflow, validate_whole
from scripts.prepare_video import sha256_file


def snapshot(store, prefix):
    """Hash exact local bytes, including original provider traces and claims."""
    return {path: sha256_file(store.root/path) for path in store.paths(prefix)}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def plan_recovery(store, source, original_job):
    if not isinstance(store, LocalFileStore) or not JOB_ID.fullmatch(original_job):
        raise ValueError('Use a local store and an exact original job ID.')
    prefix = f'hosted/jobs/{original_job}/'
    def read(name):
        return store.get(prefix+name+'.json')
    meta, original_source = read('request'), read('source')
    if not meta or meta.get('source_transport') != 'verified_local':
        raise ValueError('Recovery requires the original verified-local workflow.')
    source.validate_job(original_job, meta)
    if (not original_source or original_source.get('sha256') != source.sha256
            or original_source.get('size_bytes') != source.size_bytes):
        raise ValueError('Saved source differs from the verified original.')
    if not read('released') or (read('terminal') or {}).get('status') != 'incomplete':
        raise ValueError('Only a released incomplete run can be forked.')
    tasks = store.paths(prefix+'workflow/tasks/')
    if tasks != [prefix+'workflow/tasks/whole.json']:
        raise ValueError('Recovery is restricted to a failed first-pass index.')
    for name in ('attention', 'upload-unknown', 'workflow/state/whole/attention'):
        if read(name):
            raise ValueError('An unknown provider outcome requires separate operator recovery.')
    claims = store.paths(prefix+'operations/claims/')
    if claims and not read('operations/done/'+Path(claims[-1]).stem):
        raise ValueError('Original operation has not finished.')
    if ((read('upload') or {}).get('name') and
            not (read('cleanup-file') or {}).get('api_accepted')):
        raise ValueError('Original upload cleanup is unconfirmed.')
    if ((read('workflow/state/whole/interaction') or {}).get('id') and
            not (read('workflow/state/whole/clean-interaction') or {}).get('api_accepted')):
        raise ValueError('Original interaction cleanup is unconfirmed.')
    provider = read('workflow/state/whole/provider-result')
    final = read('workflow/state/whole/final') or {}
    request = read('workflow/state/whole/request')
    if (not provider or provider.get('status') != 'completed' or final.get('status') != 'incomplete'
            or not request or not isinstance(request.get('prompt'), str)):
        raise ValueError('A completed provider response and failed saved index are required.')
    parsed, repairs = validate_whole(provider['output_text'], original_source['duration_seconds'])
    reused_usage = usage(provider.get('usage'))
    if not reused_usage or type(reused_usage.get('total_tokens')) is not int:
        raise ValueError('Original provider usage must be recorded.')
    before = snapshot(store, prefix)
    recovery = {'kind': 'saved_whole_index_format_recovery', 'original_job_id': original_job,
        'original_status': 'incomplete', 'original_provider_status': 'completed',
        'reused_generation_results': 1, 'reused_usage': reused_usage,
        'new_generation_requests_at_fork': 0, 'source_sha256': source.sha256,
        'original_files_sha256': digest(before), 'original_file_count': len(before),
        'provider_result_sha256': before[prefix+'workflow/state/whole/provider-result.json'],
        'raw_output_sha256': hashlib.sha256(provider['output_text'].encode()).hexdigest(),
        'format_repairs': repairs,
        'usage_note': 'Reused first-pass usage is historical. Job usage counts only new clip, frame and crop calls.'}
    return {'meta': meta, 'source': original_source, 'provider': provider, 'request': request,
            'tokens': read('workflow/state/whole/tokens'), 'parsed': parsed, 'before': before,
            'recovery': recovery}


def fork_index(store, source, original_job, *, request_id, secret, access, origin):
    plan = plan_recovery(store, source, original_job)
    meta = plan['meta']
    host = urlsplit(origin)
    if (host.scheme != 'http' or host.hostname not in {'127.0.0.1', 'localhost'}
            or host.username or host.password or host.path or host.query or host.fragment):
        raise ValueError('Use the prepared loopback demo origin.')
    if not secret or not access:
        raise ValueError('Load the existing private demo configuration.')
    new_job = hmac.new(secret.encode(), f'job:{meta["owner"]}:{request_id}'.encode(), hashlib.sha256).hexdigest()[:32]
    prefix = f'hosted/jobs/{new_job}/'
    if new_job == original_job or store.paths(prefix):
        raise ValueError('Choose a fresh recovery request ID; existing runs cannot be overwritten.')
    def no_provider():
        raise AssertionError('Index recovery must never construct a provider client.')
    app = create_app(store=store, client_factory=no_provider, config={
        'SECRET': secret, 'ACCESS': access, 'ORIGIN': origin, 'COOKIE_SECURE': False,
        'LOCAL_SOURCE': {'filename': source.path.name, 'sha256': source.sha256, 'size_bytes': source.size_bytes}})
    with app.test_client() as client:
        session = signed({'scope':'session', 'owner':meta['owner'], 'exp':time.time()+3600}, secret)
        client.set_cookie(COOKIE, session, domain=host.hostname, secure=False, httponly=True)
        response = client.post('/api/hosted/jobs', base_url=origin, headers={'Origin': origin}, json={
            'filename':source.path.name, 'size_bytes':source.size_bytes, 'source_sha256':source.sha256,
            'question':meta['question'], 'media_kind':meta['media_kind'], 'workflow':'parallel_inspection',
            'request_id':request_id, 'rights_confirmed':True})
    if response.status_code != 201 or response.json.get('job_id') != new_job:
        raise RuntimeError(f'Recovery reservation failed with HTTP {response.status_code}; no worker was queued.')
    def save(name, value):
        if not store.create(prefix+name+'.json', value):
            raise RuntimeError('Recovery seed already exists; no worker was queued.')
    save('derived-from', {'job_id': original_job, 'kind': plan['recovery']['kind']})
    save('source', plan['source'])
    save('upload', {'reused_completed_first_pass':True})
    save('recovery', plan['recovery'])
    flow = Workflow(store, new_job, store.get(prefix+'request.json'), None)
    flow.initialize()
    save('workflow/state/whole/request', plan['request'])
    if plan['tokens'] is not None:
        save('workflow/state/whole/tokens', plan['tokens'])
    save('workflow/state/whole/provider-result', plan['provider'])
    save('workflow/state/whole/final', {'status':'completed', 'parsed':plan['parsed'],
        'format_repairs':plan['recovery']['format_repairs'], 'reused_from_job':original_job,
        'model_returned':plan['provider'].get('model_returned'),
        'navigation_calls':plan['provider'].get('navigation_calls',0),
        'navigation_results':plan['provider'].get('navigation_results',0)})
    after = snapshot(store, f'hosted/jobs/{original_job}/')
    if after != plan['before'] or sha256_file(source.path) != source.sha256:
        raise RuntimeError('Original state or source changed; recovery was not queued.')
    save('recovery-original-hashes', {'before':plan['before'], 'after':after})
    # Publishing this final marker permits the unchanged worker to start at clips.
    save('worker-requested', {'at':time.time(), 'derived_from':original_job})
    return {'job_id':new_job, 'original_job_id':original_job, 'status':'queued_worker',
            'original_unchanged':True, 'reused_usage':plan['recovery']['reused_usage'],
            'format_repairs':plan['recovery']['format_repairs'], 'new_generation_requests':0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store-dir', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--size-bytes', type=int, required=True)
    parser.add_argument('--from-job', required=True)
    parser.add_argument('--request-id', required=True)
    parser.add_argument('--origin', default='http://127.0.0.1:8100')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    store = LocalFileStore(args.store_dir)
    source = VerifiedSource(args.source, args.sha256, args.size_bytes)
    if args.apply:
        result = fork_index(store, source, args.from_job, request_id=args.request_id,
            secret=os.environ.get('ARGON_SESSION_SECRET',''), access=os.environ.get('ARGON_DEMO_ACCESS_CODE',''), origin=args.origin)
    else:
        result = {'status':'validated_not_applied', **plan_recovery(store, source, args.from_job)['recovery']}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
