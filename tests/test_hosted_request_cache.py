"""Request isolation, immutable claims and read-after-write state cache checks."""
from collections import Counter
from copy import deepcopy

from flask import Flask, request
import pytest

from scripts.hosted_request_cache import RequestCachedStore


class Store:
    def __init__(self):
        self.records = {}
        self.calls = Counter()
        self.raise_after_write = False

    def get(self, path):
        self.calls['get', path] += 1
        return deepcopy(self.records.get(path))

    def paths(self, prefix):
        self.calls['paths', prefix] += 1
        return [path for path in self.records if path.startswith(prefix)]

    def create(self, path, value):
        self.calls['create', path] += 1
        created = path not in self.records
        if created:
            self.records[path] = deepcopy(value)
        if self.raise_after_write:
            raise TimeoutError('uncertain write')
        return created

    def put_file(self, path, source, content_type):
        self.records[path] = {'bytes': source, 'type': content_type}
        if self.raise_after_write:
            raise TimeoutError('uncertain binary write')

    def delete(self, path):
        self.records.pop(path, None)
        if self.raise_after_write:
            raise TimeoutError('uncertain delete')


@pytest.fixture
def cache():
    app, store = Flask(__name__), Store()
    return app, store, RequestCachedStore(store)


def test_repeated_reads_are_cached_but_callers_get_independent_values(cache):
    app, store, cached = cache
    store.records['job/state'] = {'items': [{'status': 'running'}]}
    with app.test_request_context('/'):
        first = cached.get('job/state')
        first['items'][0]['status'] = 'changed locally'
        assert cached.get('job/state') == {'items': [{'status': 'running'}]}
        listed = cached.paths('job/')
        listed.clear()
        assert cached.paths('job/') == ['job/state']
        assert cached.get('job/missing') is None
        assert cached.get('job/missing') is None
    assert store.calls['get', 'job/state'] == 1
    assert store.calls['get', 'job/missing'] == 1
    assert store.calls['paths', 'job/'] == 1


def test_request_boundary_resets_cache_even_inside_shared_application_context(cache):
    app, store, cached = cache
    with app.app_context():
        with app.test_request_context('/'):
            assert cached.get('job/state') is None
            assert cached.paths('job/') == []
        store.records['job/state'] = {'status': 'completed'}
        with app.test_request_context('/'):
            assert cached.get('job/state') == {'status': 'completed'}
            assert cached.paths('job/') == ['job/state']
    assert store.calls['get', 'job/state'] == 2
    assert store.calls['paths', 'job/'] == 2


def test_create_refreshes_cached_misses_and_lists_without_skipping_atomic_claims(cache):
    app, store, cached = cache
    with app.test_request_context('/'):
        assert cached.get('job/new') is None
        assert cached.paths('job/') == []
        assert cached.paths('unrelated/') == []
        value = {'items': [1]}
        assert cached.create('job/new', value)
        value['items'].append(2)
        assert cached.get('job/new') == {'items': [1]}
        assert cached.paths('job/') == ['job/new']
        assert cached.paths('unrelated/') == []
        assert not cached.create('job/new', {'items': [9]})
        assert cached.get('job/new') == {'items': [1]}
    assert store.calls['create', 'job/new'] == 2
    assert store.calls['paths', 'job/'] == 2
    assert store.calls['paths', 'unrelated/'] == 1


def test_uncertain_write_and_delete_invalidate_cached_state(cache):
    app, store, cached = cache
    with app.test_request_context('/'):
        assert cached.get('job/new') is None
        assert cached.paths('job/') == []
        store.raise_after_write = True
        with pytest.raises(TimeoutError):
            cached.create('job/new', {'status': 'saved'})
        assert cached.get('job/new') == {'status': 'saved'}
        assert cached.paths('job/') == ['job/new']
        with pytest.raises(TimeoutError):
            cached.delete('job/new')
        assert cached.get('job/new') is None
        assert cached.paths('job/') == []
        with pytest.raises(TimeoutError):
            cached.put_file('job/clip', b'bytes', 'video/mp4')
        assert cached.paths('job/') == ['job/clip']


def test_owner_authorization_is_rechecked_for_every_request(cache):
    app, store, cached = cache
    store.records['job/request'] = {'owner': 'first'}

    @app.get('/job')
    def read_job():
        meta = cached.get('job/request')
        if meta['owner'] != request.headers.get('Owner'):
            return {}, 404
        return meta

    client = app.test_client()
    assert client.get('/job', headers={'Owner': 'first'}).status_code == 200
    assert client.get('/job', headers={'Owner': 'other'}).status_code == 404
    assert store.calls['get', 'job/request'] == 2


def test_proxies_are_isolated_and_outside_request_reads_remain_uncached(cache):
    app, store, cached = cache
    other = Store()
    other.records['job/request'] = {'owner': 'other'}
    with app.test_request_context('/'):
        assert cached.get('job/request') is None
        assert RequestCachedStore(other).get('job/request') == {'owner': 'other'}
    assert cached.get('job/request') is None
    assert cached.get('job/request') is None
    assert store.calls['get', 'job/request'] == 3


def test_full_workflow_reduces_reads_without_changing_claims_or_generation(monkeypatch):
    import api.handler as handler
    from test_hosted_workflow import Store as WorkflowStore, setup_flow, finish

    runs = []
    for enabled in (False, True):
        counts = Counter()
        originals = {name: getattr(WorkflowStore, name) for name in ('get', 'paths', 'create')}

        def counted(name):
            def call(store, *args, **kwargs):
                counts[name] += 1
                return originals[name](store, *args, **kwargs)
            return call

        with monkeypatch.context() as scoped:
            for name in originals:
                scoped.setattr(WorkflowStore, name, counted(name))
            scoped.setattr(handler, 'RequestCachedStore', RequestCachedStore if enabled else lambda store: store)
            # Reuse the full API fixture, including real dependency expansion.
            setup = setup_flow.__wrapped__()
            result = finish(setup)
        runs.append((counts, result, len(setup[4].calls), setup[4].max_running))
    baseline, cached = runs
    assert cached[0]['get'] < baseline[0]['get'] * .6
    assert cached[0]['paths'] < baseline[0]['paths']
    assert cached[0]['create'] == baseline[0]['create']
    for run in runs:
        assert run[1]['status'] == 'completed' and run[1]['released']
        assert run[2:] == (13, 2)
    assert cached[1]['usage'] == baseline[1]['usage']
    fields = ('id', 'kind', 'status', 'result', 'usage')
    assert [{key: row.get(key) for key in fields} for row in cached[1]['tasks']] == [
        {key: row.get(key) for key in fields} for row in baseline[1]['tasks']]
