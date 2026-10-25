import hashlib
from types import SimpleNamespace

import pytest

from api.handler import create_app
from scripts.hosted_worker import VerifiedSource
from scripts.serve_hosted_local import ORIGIN, create_local_app
from scripts import serve_hosted_local
from tests.test_hosted_api import MemoryStore


@pytest.fixture
def local(tmp_path, request):
    source_path = tmp_path/'original.mp4'
    source_path.write_bytes(b'verified original')
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    source = VerifiedSource(source_path, digest, source_path.stat().st_size)
    web = tmp_path/'dist'
    web.mkdir()
    (web/'index.html').write_text('<h1>Home</h1>')
    (web/'analyze').mkdir()
    (web/'analyze'/'index.html').write_text('<h1>Existing workflow</h1>')
    store = MemoryStore()
    app = create_local_app(source, store, web_root=web, port=getattr(request, 'param', 8100),
        config={'SECRET': 'local-test-secret', 'ACCESS': 'private-test-code', 'TESTING': True},
        client_factory=lambda: pytest.fail('The browser server must not call a model.'))
    client = app.test_client()

    def call(method, url, **kwargs):
        return client.open(url, method=method, base_url=app.config['ORIGIN'],
            headers={'Origin': app.config['ORIGIN'], **kwargs.pop('headers', {})}, **kwargs)

    login = call('POST', '/api/hosted/session', json={'access_code': 'private-test-code'})
    assert login.status_code == 200
    assert 'Secure' not in login.headers['Set-Cookie'] and 'HttpOnly' in login.headers['Set-Cookie']
    return app, call, store, source, web


def reserve_local(call, source, **changes):
    return call('POST', '/api/hosted/jobs', json={
        'filename': source.path.name, 'size_bytes': source.size_bytes, 'source_sha256': source.sha256,
        'request_id': 'prepared-source-001', 'workflow': 'parallel_inspection', 'rights_confirmed': True,
        **changes})


def test_local_browser_queues_exact_source_without_upload_or_model(local):
    _, call, store, source, _ = local
    config = call('GET', '/api/hosted/config').json
    assert config['source_transport'] == 'verified_local' and not config['direct_upload']
    assert config['local_source'] == {'filename': 'original.mp4', 'sha256': source.sha256, 'size_bytes': source.size_bytes}
    assert str(source.path) not in str(config)
    reserved = reserve_local(call, source)
    assert reserved.status_code == 201
    job = reserved.json
    assert job['execution'] == 'external_worker' and job['source_transport'] == 'verified_local'
    assert job['upload_capability'] is None and not store.files
    headers = {'X-Argon-Job-Token': job['job_token']}
    started = call('POST', f"/api/hosted/jobs/{job['job_id']}/start", headers=headers)
    assert started.json['stage'] == 'queued_worker'
    assert call('GET', f"/api/hosted/jobs/{job['job_id']}", headers=headers).json['stage'] == 'queued_worker'
    assert store.get(f"hosted/jobs/{job['job_id']}/worker-requested.json")
    assert not store.get(f"hosted/jobs/{job['job_id']}/transfer-claim.json")


@pytest.mark.parametrize('changes', [{'size_bytes': 1}, {'source_sha256': 'f'*64}, {'filename': 'other.webm'}])
def test_local_server_rejects_different_source_before_reservation(local, changes):
    _, call, store, source, _ = local
    assert reserve_local(call, source, **changes).status_code == 400
    assert not store.records


def test_local_source_does_not_issue_cloud_upload_grants(local):
    _, call, _, source, _ = local
    job = reserve_local(call, source).json
    response = call('POST', f"/api/hosted/jobs/{job['job_id']}/upload-grant",
        headers={'X-Argon-Job-Token': job['job_token']})
    assert response.status_code == 409


def test_static_routes_cannot_serve_private_files_or_bypass_api(local, tmp_path):
    _, call, _, _, web = local
    private = tmp_path/'private.txt'
    private.write_text('private content')
    (web/'linked.txt').symlink_to(private)
    assert call('GET', '/').status_code == 200
    assert call('GET', '/analyze/').data == b'<h1>Existing workflow</h1>'
    for path in ('/linked.txt', '/../private.txt', '/api/not-a-route'):
        assert call('GET', path).status_code == 404
    assert call('POST', '/analyze/').status_code == 405


def test_local_cookie_exception_never_applies_to_production():
    source = {'filename': 'source.mp4', 'sha256': 'a'*64, 'size_bytes': 1}
    with pytest.raises(ValueError, match='loopback'):
        create_app(config={'LOCAL_SOURCE': source, 'COOKIE_SECURE': False})
    with pytest.raises(ValueError, match='Non-Secure'):
        create_app(config={'ORIGIN': ORIGIN, 'COOKIE_SECURE': False})
    with pytest.raises(ValueError, match='basename'):
        create_app(config={'ORIGIN': ORIGIN, 'LOCAL_SOURCE': {**source, 'filename': '/secret/source.mp4'}})


def test_local_static_head_checks_availability_without_weakening_api_boundary(local):
    app, _, store, _, _ = local
    client = app.test_client()
    origin = app.config['ORIGIN']
    response = client.head('/analyze/', base_url=origin)
    assert response.status_code == 200 and not response.data
    assert response.content_length == len(b'<h1>Existing workflow</h1>')
    assert client.head('/tracer/missing.mp4', base_url=origin).status_code == 404
    assert client.head('/analyze/', base_url=origin, headers={'Origin': 'https://other.example'}).status_code == 403
    assert client.head('/analyze/', base_url='http://127.0.0.1:9999').status_code == 403
    assert client.head('/analyze/', base_url=origin, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
    assert client.head('/api/hosted/config', base_url=origin).status_code == 403
    assert client.post('/api/hosted/session', base_url=origin, json={'access_code': 'private-test-code'}).status_code == 403
    assert not store.records


@pytest.mark.parametrize('local', [8100, 8101], indirect=True)
def test_local_port_preserves_exact_host_origin_and_source_boundary(local):
    app, call, store, source, _ = local
    origin = app.config['ORIGIN']
    assert origin in {'http://127.0.0.1:8100', 'http://127.0.0.1:8101'}
    assert call('GET', '/analyze/').status_code == 200
    other_origin = 'http://127.0.0.1:8101' if origin.endswith(':8100') else ORIGIN
    assert call('POST', '/api/hosted/session', headers={'Origin': other_origin},
        json={'access_code': 'private-test-code'}).status_code == 403
    assert app.test_client().get('/api/hosted/config', base_url=other_origin).status_code == 403
    assert app.test_client().get('/api/hosted/config', base_url=origin.replace('127.0.0.1', 'localhost')).status_code == 403
    assert reserve_local(call, source, source_sha256='b'*64).status_code == 400
    assert not store.records
    job = reserve_local(call, source).json
    response = call('POST', f"/api/hosted/jobs/{job['job_id']}/start",
        headers={'X-Argon-Job-Token': job['job_token']})
    assert response.status_code == 202 and response.json['stage'] == 'queued_worker'


@pytest.mark.parametrize('port', [0, -1, 65536, True, 8101.0, '8101', None])
def test_local_app_rejects_invalid_port_before_reading_source(port):
    with pytest.raises(ValueError, match='port'):
        create_local_app(None, None, port=port)


@pytest.mark.parametrize('value', ['0', '-1', '65536', '8101.5', 'not-a-port'])
def test_local_cli_rejects_invalid_port(value):
    with pytest.raises(SystemExit) as error:
        serve_hosted_local.main(['--source', '/does-not-exist.mp4', '--sha256', 'a'*64,
            '--size-bytes', '1', '--store-dir', '/does-not-exist', '--port', value])
    assert error.value.code == 2


def test_local_cli_binds_only_loopback_on_selected_port(monkeypatch, tmp_path):
    received = {}
    monkeypatch.setattr(serve_hosted_local, 'VerifiedSource', lambda *args: 'verified-source')
    def fake_app(source, store, **kwargs):
        received['source'] = source
        received['port'] = kwargs['port']
        return SimpleNamespace(config={'SECRET': 'test', 'ACCESS': 'test'},
            run=lambda **options: received.update(options))
    monkeypatch.setattr(serve_hosted_local, 'create_local_app', fake_app)
    assert serve_hosted_local.main(['--source', '/original.mp4', '--sha256', 'a'*64,
        '--size-bytes', '1', '--store-dir', str(tmp_path/'store'), '--port', '8101']) == 0
    assert received == {'source': 'verified-source', 'port': 8101, 'host': '127.0.0.1',
        'debug': False, 'use_reloader': False, 'threaded': True}
