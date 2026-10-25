import hashlib
import json

from flask import Flask, jsonify, request
import pytest

from api.handler import COOKIE, verified
from scripts.hosted_worker import LocalSourceStore, VerifiedSource, queued_job, run_job
from tests.test_hosted_api import MemoryStore, ORIGIN

JOB = 'a'*32
SECRET = 'worker-test-secret-at-least-32-characters'


@pytest.fixture
def prepared(tmp_path):
    path = tmp_path/'source.mp4'
    path.write_bytes(b'original full recording')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    source = VerifiedSource(path, digest, path.stat().st_size)
    meta = {'execution': 'external_worker', 'workflow': 'parallel_inspection',
            'source_sha256': digest, 'size_bytes': path.stat().st_size, 'suffix': '.mp4',
            'upload_path': f'hosted/uploads/{JOB}/source.mp4', 'owner': 'browser-owner'}
    store = MemoryStore()
    store.create('hosted/account/claims/00000000.json', {'job_id': JOB})
    store.create(f'hosted/jobs/{JOB}/request.json', meta)
    return source, meta, store


def test_source_requires_expected_content_and_size(prepared):
    source, _, _ = prepared
    with pytest.raises(ValueError, match='expected'):
        VerifiedSource(source.path, 'f'*64, source.size_bytes)
    with pytest.raises(ValueError, match='expected'):
        VerifiedSource(source.path, source.sha256, source.size_bytes-1)


def test_download_only_exact_reserved_source_and_preserves_original(prepared, tmp_path):
    source, meta, store = prepared
    store.files['another-job/source.mp4'] = b'different source'
    local = LocalSourceStore(source, JOB, meta, backing=store)
    destination = tmp_path/'copied.mp4'
    assert local.download(meta['upload_path'], destination, source.size_bytes) == source.size_bytes
    assert destination.read_bytes() == source.path.read_bytes()
    assert destination.stat().st_ino != source.path.stat().st_ino
    other = tmp_path/'other.mp4'
    local.download('another-job/source.mp4', other, 100)
    assert other.read_bytes() == b'different source'
    local.delete(meta['upload_path'])
    assert source.path.read_bytes() == b'original full recording'


def test_source_change_and_size_limit_fail_before_copy(prepared, tmp_path):
    source, meta, store = prepared
    local = LocalSourceStore(source, JOB, meta, backing=store)
    target = tmp_path/'copy.mp4'
    with pytest.raises(ValueError):
        local.download(meta['upload_path'], target, source.size_bytes-1)
    assert not target.exists()
    source.path.write_bytes(b'edited recording')
    with pytest.raises(ValueError, match='changed'):
        local.download(meta['upload_path'], target, 100)
    assert not target.exists()


def test_copy_never_replaces_or_removes_existing_file(prepared, tmp_path):
    source, _, _ = prepared
    target = tmp_path/'existing.mp4'
    target.write_bytes(b'keep this')
    with pytest.raises(FileExistsError):
        source.copy_to(target, 100)
    assert target.read_bytes() == b'keep this'


@pytest.mark.parametrize('changed', [
    {'execution': 'serverless'}, {'workflow': 'one_pass'}, {'source_sha256': 'b'*64},
    {'size_bytes': 1}, {'suffix': '.mov'}, {'upload_path': 'another-job/source.mp4'},
])
def test_worker_rejects_different_job_source(prepared, changed):
    source, meta, store = prepared
    with pytest.raises(ValueError, match='Queued job'):
        LocalSourceStore(source, JOB, {**meta, **changed}, backing=store)


def test_queue_requires_marker_active_claim_and_unreleased_job(prepared):
    source, meta, store = prepared
    assert queued_job(store, source) is None
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    assert queued_job(store, source) == (JOB, meta)
    assert queued_job(store, source, 'b'*32) is None
    store.create(f'hosted/jobs/{JOB}/released.json', {'at': 2})
    assert queued_job(store, source) is None


def fake_api(*, store, config, responses, calls, client_factory, on_request=None):
    app = Flask(__name__)
    app.config.update(SECRET=SECRET, ACCESS='demo-access', ORIGIN=ORIGIN, **config)

    @app.route('/api/hosted/jobs/<job>', methods=['GET', 'DELETE'])
    @app.route('/api/hosted/jobs/<job>/start', methods=['POST'])
    def route(job):
        session = verified(request.cookies.get(COOKIE), SECRET, 'session')
        token = verified(request.headers.get('X-Argon-Job-Token'), SECRET, 'job')
        assert session['owner'] == token['owner'] == 'browser-owner'
        assert token['job_id'] == job == JOB
        assert request.headers['Origin'] == ORIGIN
        assert app.config['EXECUTE_WORKER_JOBS'] is True
        calls.append(request.method)
        if on_request:
            on_request(store, request.method)
        if request.method == 'DELETE':
            store.create(f'hosted/jobs/{JOB}/workflow/media-deleted.json', {'at': 3})
        return jsonify(responses.pop(0))

    return app


def test_worker_uses_same_owner_auth_and_cancellation_before_start(prepared, tmp_path):
    source, meta, store = prepared
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    store.create(f'hosted/jobs/{JOB}/worker-cancel-requested.json', {'at': 2})
    calls, responses = [], [{'status': 'cancelled', 'released': True}]
    result = run_job(source, store, JOB, meta, tmp_path/'run', app_factory=fake_api,
        app_kwargs={'responses': responses, 'calls': calls}, poll_seconds=0)
    assert calls == ['DELETE']
    assert result['status'] == 'cancelled'
    snapshot = json.loads((tmp_path/'run/state-00000.json').read_text())
    assert 'job_token' not in snapshot


def test_worker_preserves_unknown_result_and_stops_without_retry(prepared, tmp_path):
    source, meta, store = prepared
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    calls, responses = [], [{'status': 'attention_required', 'recovery_required': True}]
    with pytest.raises(RuntimeError, match='recovery'):
        run_job(source, store, JOB, meta, tmp_path/'run', app_factory=fake_api,
            app_kwargs={'responses': responses, 'calls': calls}, poll_seconds=0)
    assert calls == ['POST']
    assert (tmp_path/'run/state-00000.json').exists()


def test_resume_polls_existing_upload_and_never_reuploads(prepared, tmp_path):
    source, meta, store = prepared
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    store.create(f'hosted/jobs/{JOB}/upload.json', {'name': 'files/existing'})
    calls, responses = [], [{'status': 'completed', 'released': True}]
    run_job(source, store, JOB, meta, tmp_path/'run', app_factory=fake_api,
        app_kwargs={'responses': responses, 'calls': calls}, poll_seconds=0)
    assert calls == ['GET']


def test_no_marker_never_constructs_app_or_runs_models(prepared, tmp_path):
    source, meta, store = prepared
    with pytest.raises(ValueError, match='not queued'):
        run_job(source, store, JOB, meta, tmp_path/'run', app_factory=lambda **_: pytest.fail('started'))
    assert not (tmp_path/'run').exists()


def test_cancellation_arriving_during_final_poll_is_completed(prepared, tmp_path):
    source, meta, store = prepared
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    store.create(f'hosted/jobs/{JOB}/upload.json', {'name': 'files/existing'})
    def cancel_while_polling(backing, method):
        if method == 'GET':
            backing.create(f'hosted/jobs/{JOB}/worker-cancel-requested.json', {'at': 2})
    calls, responses = [], [{'status': 'completed', 'released': True},
                            {'status': 'completed', 'released': True}]
    run_job(source, store, JOB, meta, tmp_path/'run', app_factory=fake_api,
        app_kwargs={'responses': responses, 'calls': calls, 'on_request': cancel_while_polling}, poll_seconds=0)
    assert calls == ['GET', 'DELETE']


@pytest.mark.parametrize('local_disk', [False, True])
def test_real_api_and_workflow_reuse_local_original_end_to_end(prepared, tmp_path, local_disk):
    from tests.test_hosted_workflow import Media, Provider, Store
    from scripts.hosted_local_storage import LocalFileStore
    source, meta, seed = prepared
    meta.update(question=None, media_kind='general', mime_type='video/mp4')
    store = LocalFileStore(tmp_path/'store') if local_disk else Store()
    provider = Provider()
    seed.records[f'hosted/jobs/{JOB}/request.json'] = meta
    for path, record in seed.records.items():
        store.create(path, record)
    store.create(f'hosted/jobs/{JOB}/worker-requested.json', {'at': 1})
    result = run_job(source, store, JOB, meta, tmp_path/'run', poll_seconds=0, max_steps=100,
        app_kwargs={'client_factory': lambda: provider, 'workflow_media': Media(),
                    'inspector': lambda _: {'duration_seconds': 40., 'has_audio': True},
                    'config': {'TESTING': True, 'SECRET': SECRET, 'ACCESS': 'demo-access',
                               'ORIGIN': 'http://127.0.0.1:8100', 'COOKIE_SECURE': False}})
    assert result['status'] == 'completed'
    assert result['released']
    assert len(result['tasks']) == 13
    assert len(result['artifacts']) == 12
    assert provider.uploads == 5  # Original once and four derived clips.
    assert source.path.read_bytes() == b'original full recording'
    assert store.paths('hosted/uploads/') == []
    assert store.get(f'hosted/jobs/{JOB}/worker-started.json')['source_sha256'] == source.sha256
