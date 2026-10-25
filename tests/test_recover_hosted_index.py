"""Recover saved output offline; only new clip/image work reaches the provider."""
import hashlib
import json

import pytest

from api.handler import COOKIE, create_app, signed
from scripts.hosted_local_storage import LocalFileStore
from scripts.hosted_worker import VerifiedSource, queued_job, run_job
from scripts.hosted_workflow import Workflow
from scripts.recover_hosted_index import fork_index, plan_recovery, snapshot
from tests.test_hosted_workflow import Media, Provider, index

JOB = 'a'*32
OWNER = 'original-browser-owner'
PREFIX = f'hosted/jobs/{JOB}/'
ORIGIN = 'http://127.0.0.1:8100'
SECRET = 'recovery-test-secret-at-least-32-characters'


@pytest.fixture
def saved(tmp_path):
    path = tmp_path/'source.mp4'
    path.write_bytes(b'original full recording')
    source = VerifiedSource(path, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size)
    store = LocalFileStore(tmp_path/'store')
    data = index()
    data['events'][0]['id'] = 'event-with-a-technical-identifier-over-forty-characters'
    records = {
        'request': {'execution':'external_worker', 'workflow':'parallel_inspection',
            'source_transport':'verified_local', 'source_sha256':source.sha256,
            'size_bytes':source.size_bytes, 'suffix':'.mp4', 'mime_type':'video/mp4',
            'upload_path':f'hosted/uploads/{JOB}/source.mp4', 'owner':OWNER,
            'question':None, 'media_kind':'general'},
        'source': {'duration_seconds':40., 'sha256':source.sha256, 'size_bytes':source.size_bytes, 'has_audio':True},
        'upload': {'name':'files/old-source'}, 'cleanup-file': {'api_accepted':True},
        'released': {'at':1}, 'terminal': {'status':'incomplete'},
        'operations/claims/00000000': {'at':1}, 'operations/done/00000000': {'at':2},
        'workflow/tasks/whole': {'id':'whole', 'kind':'whole_video'},
        'workflow/state/whole/interaction': {'id':'old-interaction'},
        'workflow/state/whole/clean-interaction': {'api_accepted':True},
        'workflow/state/whole/request': {'prompt':'Inspect this entire recording.',
            'generation_config':{'thinking_level':'high','max_output_tokens':32768}},
        'workflow/state/whole/tokens': {'total_tokens':25},
        'workflow/state/whole/provider-result': {'status':'completed', 'output_text':json.dumps(data),
            'usage':{'total_tokens':279349}, 'model_returned':'gemini-4-argon'},
        'workflow/state/whole/final': {'status':'incomplete','error':'ValidationError'},
    }
    for name, value in records.items():
        assert store.create(PREFIX+name+'.json', value)
    store.create('hosted/account/claims/00000000.json', {'job_id':JOB,'owner':OWNER})
    return source, store


def fork(saved, **kwargs):
    source, store = saved
    return fork_index(store, source, JOB, request_id='recover-first-pass-001',
        secret=SECRET, access='demo-access', origin=ORIGIN, **kwargs)


def replace(store, name, value):
    # Test-only corruption of an input fixture; the recovery never overwrites.
    (store.root/(PREFIX+name+'.json')).write_text(json.dumps(value))


def test_dry_plan_makes_no_changes_and_repairs_format_only(saved):
    source, store = saved
    before = snapshot(store, '')
    plan = plan_recovery(store, source, JOB)
    assert snapshot(store, '') == before
    assert len(plan['recovery']['format_repairs']) == 1
    assert plan['recovery']['reused_usage'] == {'total_tokens':279349}
    original = json.loads(plan['provider']['output_text'])
    normalized = plan['parsed']
    assert len(normalized['events'][0]['id']) <= 40
    original['events'][0]['id'] = normalized['events'][0]['id']
    assert original == normalized


def test_fork_reserves_same_owner_and_keeps_original_resource_claims_out(saved):
    source, store = saved
    before = snapshot(store, PREFIX)
    result = fork(saved)
    prefix = f'hosted/jobs/{result["job_id"]}/'
    assert result['new_generation_requests'] == 0
    assert result['original_unchanged'] and snapshot(store, PREFIX) == before
    assert store.get(prefix+'request.json')['owner'] == OWNER
    assert store.get(prefix+'source.json') == store.get(PREFIX+'source.json')
    assert store.get(prefix+'upload.json') == {'reused_completed_first_pass':True}
    assert store.get(prefix+'workflow/state/whole/provider-result.json') == store.get(PREFIX+'workflow/state/whole/provider-result.json')
    for name in ('interaction', 'submission-claim', 'upload', 'upload-claim'):
        assert store.get(prefix+'workflow/state/whole/'+name+'.json') is None
    assert store.get(prefix+'workflow/state/whole/final.json').get('usage') is None
    assert queued_job(store, source)[0] == result['job_id']
    flow = Workflow(store, result['job_id'], store.get(prefix+'request.json'), None)
    summary = flow.summary()
    assert summary['usage']['reported_total_tokens'] == 0
    assert summary['usage']['generation_attempts'] == 0
    assert summary['recovery']['reused_usage'] == {'total_tokens':279349}
    assert summary['tasks'][0]['reused_from_job'] == JOB


def test_worker_continues_derived_evidence_without_whole_call_or_old_cleanup(saved, tmp_path):
    source, store = saved
    before = snapshot(store, PREFIX)
    recovery = fork(saved)
    job = recovery['job_id']
    meta = store.get(f'hosted/jobs/{job}/request.json')
    provider = Provider()
    result = run_job(source, store, job, meta, tmp_path/'run', poll_seconds=0, max_steps=100,
        app_kwargs={'client_factory':lambda:provider, 'workflow_media':Media(),
            'inspector':lambda _: {'duration_seconds':40.,'has_audio':True},
            'config':{'TESTING':True, 'SECRET':SECRET,'ACCESS':'demo-access',
                      'ORIGIN':ORIGIN, 'COOKIE_SECURE':False}})
    assert result['status'] == 'completed' and result['released']
    assert len(result['artifacts']) == 12
    assert len(provider.calls) == 12 and provider.uploads == 4
    assert all(kind != 'whole_video' for kind, _ in provider.calls.values())
    assert 'old-interaction' not in provider.deleted and 'files/old-source' not in provider.deleted
    assert result['usage'] == {'reported_total_tokens':1200, 'generation_attempts':12,
                              'usage_complete':True, 'invoice_cost':None}
    assert result['recovery']['reused_usage'] == {'total_tokens':279349}
    assert snapshot(store, PREFIX) == before
    assert source.path.read_bytes() == b'original full recording'


@pytest.mark.parametrize(('name','value'), [
    ('released', None), ('terminal', {'status':'completed'}),
    ('workflow/state/whole/provider-result', {'status':'in_progress'}),
    ('attention', {'reason':'unknown'}), ('upload-unknown', {'reason':'unknown'}),
    ('workflow/state/whole/attention', {'reason':'unknown'}),
    ('operations/done/00000000', None), ('cleanup-file', {'api_accepted':False}),
    ('workflow/state/whole/clean-interaction', {'api_accepted':False}),
    ('source', {'sha256':'f'*64,'size_bytes':1}),
])
def test_ineligible_original_is_rejected_without_new_records(saved, name, value):
    source, store = saved
    path = store.root/(PREFIX+name+'.json')
    if value is None:
        path.unlink()
    elif path.exists():
        replace(store, name, value)
    else:
        store.create(PREFIX+name+'.json', value)
    before = snapshot(store, '')
    with pytest.raises(ValueError):
        fork(saved)
    assert snapshot(store, '') == before


def test_invalid_time_or_extra_task_is_not_repaired(saved):
    _, store = saved
    provider = store.get(PREFIX+'workflow/state/whole/provider-result.json')
    data = json.loads(provider['output_text'])
    data['events'][0]['end_seconds'] = 1000
    provider['output_text'] = json.dumps(data)
    replace(store, 'workflow/state/whole/provider-result', provider)
    before = snapshot(store, '')
    with pytest.raises(ValueError):
        fork(saved)
    assert snapshot(store, '') == before


def test_existing_recovery_cannot_be_overwritten(saved):
    _, store = saved
    fork(saved)
    before = snapshot(store, '')
    with pytest.raises(ValueError, match='fresh'):
        fork(saved)
    assert snapshot(store, '') == before


def test_active_job_is_visible_to_original_browser_owner(saved):
    source, store = saved
    result = fork(saved)
    app = create_app(store=store, client_factory=lambda:pytest.fail('provider accessed'),
        config={'SECRET':SECRET,'ACCESS':'demo-access','ORIGIN':ORIGIN,'COOKIE_SECURE':False,
            'LOCAL_SOURCE':{'filename':source.path.name,'sha256':source.sha256,'size_bytes':source.size_bytes}})
    with app.test_client() as client:
        client.set_cookie(COOKIE, signed({'scope':'session','owner':OWNER,'exp':9999999999},SECRET), domain='127.0.0.1')
        response = client.get('/api/hosted/active-job', base_url=ORIGIN)
    assert response.status_code == 200
    assert response.json['job_id'] == result['job_id']
