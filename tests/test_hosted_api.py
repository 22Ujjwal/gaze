import copy
import hashlib
import threading
from types import SimpleNamespace

import pytest

from api.handler import MAX_BYTES, MAX_SECONDS, create_app

ORIGIN = "https://argon-hospital.vercel.app"


class MemoryStore:
    def __init__(self):
        self.records, self.files = {}, {}
        self.lock = threading.Lock()

    def get(self, path):
        return copy.deepcopy(self.records.get(path))

    def create(self, path, value):
        with self.lock:
            if path in self.records:
                return False
            self.records[path] = copy.deepcopy(value)
            return True

    def paths(self, prefix):
        return [path for path in self.records if path.startswith(prefix)]

    def download(self, path, destination, max_bytes):
        data = self.files[path]
        if len(data) > max_bytes:
            raise ValueError("too big")
        destination.write_bytes(data)
        return len(data)

    def delete(self, path):
        self.files.pop(path, None)


class Provider:
    def __init__(self):
        self.uploads = self.creates = self.deletes = self.cancels = 0
        self.token_count = 123
        self.create_error = None
        self.file_state = "ACTIVE"
        self.result_status = "completed"
        self.files = SimpleNamespace(upload=self.upload, get=self.file_get, delete=self.file_delete)
        self.models = SimpleNamespace(count_tokens=lambda **_: SimpleNamespace(total_tokens=self.token_count))
        self.interactions = SimpleNamespace(create=self.create, get=self.get, delete=self.delete, cancel=self.cancel)

    def upload(self, **_):
        self.uploads += 1
        return SimpleNamespace(name="files/test")

    def file_get(self, **_):
        return SimpleNamespace(state=self.file_state, uri="https://generativelanguage.googleapis.com/files/test")

    def file_delete(self, **_):
        self.deletes += 1

    def create(self, **_):
        self.creates += 1
        if self.create_error:
            raise self.create_error
        return SimpleNamespace(id="interaction-test")

    def get(self, **_):
        return {"id": "interaction-test", "status": self.result_status, "model": "gemini-4-argon",
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": "00:02 A blue shape moves."}]}],
                "usage": {"total_tokens": 432}}

    def delete(self, **_):
        self.deletes += 1

    def cancel(self, **_):
        self.cancels += 1
        self.result_status = "cancelled"
        return self.get()

    def close(self):
        pass


@pytest.fixture
def setup():
    store, provider = MemoryStore(), Provider()
    duration = {"value": 6}
    app = create_app(store=store, client_factory=lambda: provider,
                     inspector=lambda _: {"duration_seconds": duration["value"], "has_audio": True},
                     config={"TESTING": True, "SECRET": "test-secret-at-least-32-characters", "ACCESS": "private-code"})
    client = app.test_client()

    def call(method, path, **kwargs):
        headers = {"Origin": ORIGIN, **kwargs.pop("headers", {})}
        return client.open(path, method=method, base_url=ORIGIN, headers=headers, **kwargs)

    assert call("POST", "/api/hosted/session", json={"access_code": "private-code"}).status_code == 200
    return app, client, call, store, provider, duration


def reserve(call, store, request_id="request-001", **overrides):
    body = {"filename": "clip.mp4", "size_bytes": 5, "request_id": request_id,
            "source_sha256": hashlib.sha256(b"video").hexdigest(),
            "question": "What happens?", "media_kind": "synthetic", "rights_confirmed": True, **overrides}
    response = call("POST", "/api/hosted/jobs", json=body)
    if response.status_code == 201:
        job = response.json
        store.files[job["upload_path"]] = b"video"
        return job
    return response


def job_call(call, job, method="GET", suffix=""):
    return call(method, f"/api/hosted/jobs/{job['job_id']}{suffix}",
                headers={"X-Argon-Job-Token": job["job_token"]})


def test_full_workflow_records_usage_then_cleans(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    assert job_call(call, job, "POST", "/start").json["stage"] == "processing"
    assert job_call(call, job).json["stage"] == "generating"
    result = job_call(call, job).json
    assert result["status"] == "completed"
    assert result["result"]["usage"]["total_tokens"] == 432
    assert result["result"]["output_text"] == "00:02 A blue shape moves."
    assert result["token_preflight"]["kind"] == "static_default_estimate"
    assert result["released"] and all(result["cleanup"].values())
    assert provider.creates == 1 and provider.uploads == 1
    assert not store.files


def test_repeated_start_and_poll_never_recreates(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    job_call(call, job, "POST", "/start")
    for _ in range(4):
        assert job_call(call, job).status_code == 200
    assert provider.creates == 1 and provider.uploads == 1
    # Replaying the original client request returns the same completed job.
    assert reserve(call, store)["job_id"] == job["job_id"]


def test_idempotency_conflict_and_global_active_limit(setup):
    _, _, call, store, _, _ = setup
    job = reserve(call, store)
    assert reserve(call, store)["job_id"] == job["job_id"]
    assert reserve(call, store, question="Changed?").status_code == 409
    assert reserve(call, store, request_id="request-002").status_code == 409
    assert job_call(call, job, "DELETE").json["released"]
    assert isinstance(reserve(call, store, request_id="request-002"), dict)


@pytest.mark.parametrize("size", [0, -1, MAX_BYTES + 1, True, "5"])
def test_size_checked_before_reserving(setup, size):
    _, _, call, store, provider, _ = setup
    assert reserve(call, store, size_bytes=size).status_code == 400
    assert provider.creates == 0 and not store.records


@pytest.mark.parametrize("duration", [0, MAX_SECONDS + 1, float("nan"), float("inf")])
def test_duration_checked_before_provider_upload(setup, duration):
    _, _, call, store, provider, measured = setup
    measured["value"] = duration
    job = reserve(call, store)
    result = job_call(call, job, "POST", "/start").json
    assert result["status"] == "failed" and result["released"]
    assert provider.uploads == 0 and provider.creates == 0


def test_declared_size_must_match_uploaded_bytes(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    store.files[job["upload_path"]] = b"different"
    assert job_call(call, job, "POST", "/start").json["status"] == "failed"
    assert provider.uploads == 0


def test_source_hash_rejects_same_size_different_file(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    store.files[job["upload_path"]] = b"other"
    assert job_call(call, job, "POST", "/start").json["status"] == "failed"
    assert provider.uploads == 0


def test_token_context_guard_prevents_generation(setup):
    _, _, call, store, provider, _ = setup
    provider.token_count = 1_048_576
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    response = job_call(call, job).json
    assert response["status"] == "budget_exceeded" and response["released"]
    assert provider.creates == 0


def test_uncertain_submission_is_never_retried_or_unlocked(setup):
    _, _, call, store, provider, _ = setup
    provider.create_error = TimeoutError("private API URL/token must not leak")
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    for _ in range(3):
        response = job_call(call, job)
        assert response.json["stage"] == "attention_required"
        assert "private API" not in response.text
    assert provider.creates == 1
    assert job_call(call, job, "DELETE").status_code == 409
    assert reserve(call, store, request_id="other-request").status_code == 409


def test_persistence_403_after_create_is_not_provider_rejection(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    original = store.create

    class PersistenceDenied(Exception):
        status_code = 403

    def denied(path, value):
        if path.endswith('/interaction.json'):
            raise PersistenceDenied()
        return original(path, value)

    store.create = denied
    response = job_call(call, job).json
    assert response["status"] == "attention_required"
    assert response["recovery_required"]
    assert not response["released"] and provider.deletes == 0
    saved = store.get(f"hosted/jobs/{job['job_id']}/attention.json")
    assert saved["returned_interaction_id"] == "interaction-test"
    assert job_call(call, job, "DELETE").status_code == 409


def test_persistence_403_after_file_upload_keeps_cleanup_unresolved(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    original = store.create

    class PersistenceDenied(Exception):
        status_code = 403

    def denied(path, value):
        if path.endswith('/upload.json'):
            raise PersistenceDenied()
        return original(path, value)

    store.create = denied
    response = job_call(call, job, "POST", "/start").json
    assert response["status"] == "failed" and not response["released"]
    assert response["stage"] == "attention_required" and response["recovery_required"]
    assert response["cleanup"]["file"] is None and provider.creates == 0
    saved = store.get(f"hosted/jobs/{job['job_id']}/upload-unknown.json")
    assert saved["returned_file_name"] == "files/test"


def test_uncertain_upload_never_claims_file_deletion(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)

    def timeout(**_):
        raise TimeoutError("Do not expose credentials")

    provider.files.upload = timeout
    response = job_call(call, job, "POST", "/start")
    assert response.json["status"] == "failed" and not response.json["released"]
    assert response.json["recovery_required"]
    assert response.json["cleanup"]["file"] is None
    assert "credentials" not in response.text


def test_cancel_known_interaction_before_deleting_input(setup):
    _, _, call, store, provider, _ = setup
    provider.result_status = "in_progress"
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    job_call(call, job)
    assert job_call(call, job, "DELETE").json["status"] == "cancelled"
    assert provider.cancels == 1 and provider.deletes == 2


def test_processing_does_not_start_interaction(setup):
    _, _, call, store, provider, _ = setup
    provider.file_state = "PROCESSING"
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    assert job_call(call, job).json["stage"] == "processing"
    assert provider.creates == 0


def test_private_scope_and_cookie_required(setup):
    app, _, call, store, _, _ = setup
    job = reserve(call, store)
    assert call("GET", f"/api/hosted/jobs/{job['job_id']}").status_code == 404
    other = app.test_client()
    assert other.get(f"/api/hosted/jobs/{job['job_id']}", base_url=ORIGIN,
                     headers={"X-Argon-Job-Token": job["job_token"]}).status_code == 401
    other.post("/api/hosted/session", base_url=ORIGIN, headers={"Origin": ORIGIN}, json={"access_code": "private-code"})
    assert other.get(f"/api/hosted/jobs/{job['job_id']}", base_url=ORIGIN,
                     headers={"X-Argon-Job-Token": job["job_token"]}).status_code == 404


def test_origin_host_and_secure_cookie(setup):
    _, client, call, _, _, _ = setup
    assert call("POST", "/api/hosted/session", headers={"Origin": "https://evil.example"}, json={"access_code": "private-code"}).status_code == 403
    assert client.post("/api/hosted/session", base_url=ORIGIN, json={"access_code": "private-code"}).status_code == 403
    assert client.get("/api/hosted/config", base_url="https://evil.example").status_code == 403
    cookie = call("POST", "/api/hosted/session", json={"access_code": "private-code"}).headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie


def test_stuck_function_claim_blocks_other_operations_after_restart(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    store.create(f"hosted/jobs/{job['job_id']}/operations/claims/00000000.json", {"at": 1})
    assert job_call(call, job, "POST", "/start").status_code == 409
    assert job_call(call, job, "DELETE").status_code == 409
    assert provider.creates == 0


def test_bad_filename_question_and_rights(setup):
    _, _, call, store, _, _ = setup
    assert reserve(call, store, filename="payload.html").status_code == 400
    assert reserve(call, store, question="a" * 2001).status_code == 400
    assert reserve(call, store, rights_confirmed=False).status_code == 400
    job = reserve(call, store, filename="../../outside.mp4")
    assert job["upload_path"] == f"hosted/uploads/{job['job_id']}/source.mp4"


def test_finished_job_survives_new_app_instance(setup):
    _, client, call, store, provider, _ = setup
    job = reserve(call, store)
    job_call(call, job, "POST", "/start")
    job_call(call, job)
    job_call(call, job)
    new = create_app(store=store, client_factory=lambda: provider,
                     config={"SECRET": "test-secret-at-least-32-characters", "ACCESS": "private-code"}).test_client()
    new.set_cookie("argon_session", client.get_cookie("argon_session", domain="argon-hospital.vercel.app").value,
                   domain="argon-hospital.vercel.app")
    response = new.get(f"/api/hosted/jobs/{job['job_id']}", base_url=ORIGIN,
                       headers={"X-Argon-Job-Token": job["job_token"]})
    assert response.json["status"] == "completed" and provider.creates == 1


def test_reserve_legacy_job_without_workflow_field(setup):
    _,_,call,store,_,_=setup
    job=reserve(call,store)
    store.records[f"hosted/jobs/{job['job_id']}/request.json"].pop('workflow')
    replay=reserve(call,store)
    assert isinstance(replay,dict) and replay['job_id']==job['job_id']


def test_large_source_limit_and_executor_are_explicit(setup):
    from api.handler import SERVERLESS_MAX_BYTES
    _, _, call, store, provider, _ = setup
    config = call('GET', '/api/hosted/config').json
    assert config['max_upload_bytes'] == 2 * 1024**3
    assert config['serverless_max_upload_bytes'] == SERVERLESS_MAX_BYTES
    assert config['large_source_execution'] == 'external_worker'
    assert reserve(call, store, size_bytes=SERVERLESS_MAX_BYTES + 1).status_code == 400
    job = reserve(call, store, size_bytes=SERVERLESS_MAX_BYTES + 1, workflow='parallel_inspection')
    assert job['execution'] == 'external_worker'
    assert provider.uploads == 0 and provider.creates == 0


def test_large_job_browser_only_queues_and_reads_without_worker_lock(setup):
    from api.handler import SERVERLESS_MAX_BYTES
    _, _, call, store, provider, _ = setup
    job = reserve(call, store, size_bytes=SERVERLESS_MAX_BYTES + 1, workflow='parallel_inspection')
    prefix = f"hosted/jobs/{job['job_id']}/"
    first = job_call(call, job, 'POST', '/start')
    assert first.status_code == 202 and first.json['stage'] == 'queued_worker'
    assert store.get(prefix + 'worker-requested.json')
    assert not store.get(prefix + 'transfer-claim.json')
    assert not store.paths(prefix + 'operations/')
    # A live worker may hold its lock during the complete source upload. The
    # browser can still read completed evidence and request cancellation.
    store.create(prefix + 'operations/claims/00000000.json', {'at': 1})
    store.create(prefix + 'worker-started.json', {'at': 2})
    assert job_call(call, job).json['stage'] == 'worker_starting'
    assert job_call(call, job, 'POST', '/start').status_code == 202
    cancelled = job_call(call, job, 'DELETE')
    assert cancelled.status_code == 202 and cancelled.json['stage'] == 'cancelling'
    assert cancelled.json['cancellation_requested']
    assert store.get(prefix + 'worker-cancel-requested.json')
    assert not store.get(prefix + 'terminal.json')
    assert provider.uploads == provider.creates == provider.cancels == provider.deletes == 0
    assert reserve(call, store, request_id='different-request').status_code == 409


def test_worker_executes_existing_routes_and_larger_download_limit(setup, monkeypatch):
    import api.handler as handler
    from test_hosted_workflow import Media
    app, _, call, store, provider, _ = setup
    # Use a tiny threshold to exercise the real upload path without allocating
    # a 100 MiB fixture. The production cap itself is asserted separately.
    monkeypatch.setattr(handler, 'SERVERLESS_MAX_BYTES', 4)
    job = reserve(call, store, workflow='parallel_inspection')
    assert job['execution'] == 'external_worker'
    job_call(call, job, 'POST', '/start')
    downloads = []
    original = store.download

    def checked_download(path, target, limit):
        downloads.append(limit)
        return original(path, target, limit)

    store.download = checked_download
    app.config['EXECUTE_WORKER_JOBS'] = True
    # Substitute only the decoder; storage, source hash, reservation, provider
    # upload and operation serialization remain the actual handler paths.
    monkeypatch.setattr(handler.hosted_media, 'validate_source', Media.validate_source)
    result = job_call(call, job, 'POST', '/start')
    assert result.status_code == 202 and result.json['stage'] == 'processing'
    assert downloads == [MAX_BYTES]
    assert provider.uploads == 1 and provider.creates == 0
    prefix = f"hosted/jobs/{job['job_id']}/"
    assert store.get(prefix + 'transfer-claim.json')
    assert store.get(prefix + 'source.json')['sha256'] == hashlib.sha256(b'video').hexdigest()
    assert len(store.paths(prefix + 'operations/claims/')) == 1


def test_worker_can_cancel_queued_source_before_upload(setup, monkeypatch):
    import api.handler as handler
    app, _, call, store, provider, _ = setup
    monkeypatch.setattr(handler, 'SERVERLESS_MAX_BYTES', 4)
    job = reserve(call, store, workflow='parallel_inspection')
    assert job_call(call, job, 'DELETE').status_code == 202
    app.config['EXECUTE_WORKER_JOBS'] = True
    result = job_call(call, job, 'DELETE')
    assert result.status_code == 200 and result.json['status'] == 'cancelled'
    assert result.json['released'] and not store.files
    assert provider.uploads == provider.creates == 0


def test_completed_external_media_can_be_deleted_without_worker(setup, monkeypatch):
    import api.handler as handler
    _, _, call, store, provider, _ = setup
    monkeypatch.setattr(handler, 'SERVERLESS_MAX_BYTES', 4)
    job = reserve(call, store, workflow='parallel_inspection')
    prefix = f"hosted/jobs/{job['job_id']}/"
    store.create(prefix + 'terminal.json', {'status': 'completed'})
    store.create(prefix + 'released.json', {'at': 1})
    for kind in ('file', 'interaction'):
        store.create(prefix + f'cleanup-{kind}.json', {'api_accepted': True})
    result = job_call(call, job, 'DELETE')
    assert result.status_code == 200 and result.json['status'] == 'completed'
    assert not result.json['media_retained'] and not store.files
    assert store.get(prefix + 'workflow/media-deleted.json')
    assert not store.get(prefix + 'worker-cancel-requested.json')
    assert provider.uploads == provider.creates == provider.deletes == 0


def test_legacy_execution_field_replays_as_serverless(setup):
    _, _, call, store, _, _ = setup
    job = reserve(call, store)
    store.records[f"hosted/jobs/{job['job_id']}/request.json"].pop('execution')
    assert reserve(call, store)['job_id'] == job['job_id']


def test_cancel_finishes_cleanup_when_worker_releases_during_queue_write(setup, monkeypatch):
    import api.handler as handler
    _, _, call, store, provider, _ = setup
    monkeypatch.setattr(handler, 'SERVERLESS_MAX_BYTES', 4)
    job = reserve(call, store, workflow='parallel_inspection')
    prefix = f"hosted/jobs/{job['job_id']}/"
    original = store.create

    def completing_worker(path, value):
        created = original(path, value)
        if path == prefix + 'worker-cancel-requested.json':
            original(prefix + 'terminal.json', {'status': 'completed'})
            original(prefix + 'released.json', {'at': 1})
            for kind in ('file', 'interaction'):
                original(prefix + f'cleanup-{kind}.json', {'api_accepted': True})
        return created

    store.create = completing_worker
    result = job_call(call, job, 'DELETE')
    assert result.status_code == 200 and result.json['status'] == 'completed'
    assert not result.json['media_retained'] and not store.files
    assert store.get(prefix + 'workflow/media-deleted.json')
    assert provider.uploads == provider.creates == provider.deletes == 0


def test_active_job_recovery_is_owner_scoped_and_session_bounded(setup):
    import time
    from api.handler import COOKIE, signed, verified
    app, client, call, store, provider, _ = setup
    assert call('GET', '/api/hosted/active-job').json == {'job_id': None}
    job = reserve(call, store)
    secret = app.config['SECRET']
    cookie = client.get_cookie(COOKIE, domain='argon-hospital.vercel.app').value
    owner = verified(cookie, secret, 'session')['owner']
    expiry = time.time() + 90
    short_session = signed({'scope': 'session', 'owner': owner, 'exp': expiry}, secret)
    client.set_cookie(COOKIE, short_session, domain='argon-hospital.vercel.app')
    response = call('GET', '/api/hosted/active-job')
    assert set(response.json) == {'job_id', 'job_token'}
    assert response.json['job_id'] == job['job_id']
    token = verified(response.json['job_token'], secret, 'job')
    assert token['owner'] == owner and token['exp'] == expiry
    other = app.test_client()
    assert other.get('/api/hosted/active-job', base_url=ORIGIN).status_code == 401
    other.post('/api/hosted/session', base_url=ORIGIN, headers={'Origin': ORIGIN},
               json={'access_code': 'private-code'})
    assert other.get('/api/hosted/active-job', base_url=ORIGIN).json == {'job_id': None}
    store.create(f"hosted/jobs/{job['job_id']}/released.json", {'at': 1})
    assert call('GET', '/api/hosted/active-job').json == {'job_id': None}
    assert provider.uploads == provider.creates == 0


def test_upload_grant_recovers_same_source_without_extending_session(setup):
    import time
    from api.handler import COOKIE, signed, verified, SERVERLESS_MAX_BYTES
    app, client, call, store, provider, _ = setup
    job = reserve(call, store, size_bytes=SERVERLESS_MAX_BYTES + 1, workflow='parallel_inspection')
    store.files.clear()  # The original browser navigation interrupted its upload.
    secret = app.config['SECRET']
    owner = verified(client.get_cookie(COOKIE, domain='argon-hospital.vercel.app').value, secret, 'session')['owner']
    expiry = time.time() + 90
    client.set_cookie(COOKIE, signed({'scope': 'session', 'owner': owner, 'exp': expiry}, secret),
                      domain='argon-hospital.vercel.app')
    before = copy.deepcopy(store.records)
    response = job_call(call, job, 'POST', '/upload-grant')
    assert response.status_code == 200
    data = response.json
    assert data['upload_path'] == job['upload_path'] and data['size_bytes'] == SERVERLESS_MAX_BYTES + 1
    assert data['source_sha256'] == hashlib.sha256(b'video').hexdigest()
    assert data['filename'] == 'source.mp4' and data['mime_type'] == 'video/mp4'
    assert data['upload_complete'] is False
    grant = verified(data['upload_capability'], secret, 'upload')
    assert grant['exp'] == expiry and grant['owner'] == owner
    assert grant['size_bytes'] == data['size_bytes'] and grant['pathname'] == data['upload_path']
    assert store.records == before and provider.uploads == provider.creates == 0


def test_upload_grant_detects_only_complete_exact_reserved_blob(setup):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    store.paths = lambda prefix: [path for path in [*store.records, *store.files] if path.startswith(prefix)]
    assert job_call(call, job, 'POST', '/upload-grant').json['upload_complete'] is True
    store.files = {job['upload_path'] + '.part-001': b'partial'}
    assert job_call(call, job, 'POST', '/upload-grant').json['upload_complete'] is False
    assert provider.uploads == provider.creates == 0


@pytest.mark.parametrize('marker', ['worker-requested', 'worker-cancel-requested', 'transfer-claim',
                                   'upload', 'terminal', 'submission-claim', 'attention', 'upload-unknown'])
def test_upload_grant_cannot_reupload_a_started_or_stopped_job(setup, marker):
    _, _, call, store, provider, _ = setup
    job = reserve(call, store)
    store.create(f"hosted/jobs/{job['job_id']}/{marker}.json", {'at': 1})
    assert job_call(call, job, 'POST', '/upload-grant').status_code == 409
    assert provider.uploads == provider.creates == 0


def test_upload_grant_requires_current_slot_and_job_capability(setup):
    _, _, call, store, _, _ = setup
    job = reserve(call, store)
    assert call('POST', f"/api/hosted/jobs/{job['job_id']}/upload-grant").status_code == 404
    store.create('hosted/account/claims/99999999.json', {'job_id': 'b'*32})
    assert job_call(call, job, 'POST', '/upload-grant').status_code == 409
