from concurrent.futures import ThreadPoolExecutor
import os
import stat

import pytest

from scripts.hosted_local_storage import LocalFileStore


@pytest.fixture
def store(tmp_path):
    return LocalFileStore(tmp_path/'private-store')


def test_create_is_atomic_exclusive_and_restart_persists(store):
    def write(n):
        return store.create('jobs/test/result.json', {'attempt': n})
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(write, range(24)))
    assert sum(results) == 1
    saved = store.get('jobs/test/result.json')
    reopened = LocalFileStore(store.root)
    assert reopened.get('jobs/test/result.json') == saved
    assert reopened.paths('jobs/') == ['jobs/test/result.json']
    assert not reopened.create('jobs/test/result.json', {'changed': True})
    assert reopened.get('jobs/test/result.json') == saved
    for path in [store.root, store.root/'jobs', store.root/'jobs/test']:
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    assert stat.S_IMODE((store.root/'jobs/test/result.json').stat().st_mode) == 0o600


def test_media_ranges_size_guard_and_no_overwrite(store, tmp_path):
    source = tmp_path/'clip.mp4'
    source.write_bytes(b'0123456789')
    store.put_file('derived/clip.mp4', source, 'video/mp4')
    assert store.read_range('derived/clip.mp4', 3, 6) == b'3456'
    with pytest.raises(ValueError):
        store.read_range('derived/clip.mp4', 3, 30)
    with pytest.raises(FileExistsError):
        store.put_file('derived/clip.mp4', source, 'video/mp4')
    output = tmp_path/'download.mp4'
    assert store.download('derived/clip.mp4', output, 10) == 10
    assert output.read_bytes() == source.read_bytes()
    limited = tmp_path/'too-large.mp4'
    with pytest.raises(ValueError):
        store.download('derived/clip.mp4', limited, 5)
    assert not limited.exists()
    store.delete('derived/clip.mp4')
    store.delete('derived/clip.mp4')
    assert source.read_bytes() == b'0123456789'
    assert store.paths('derived/') == []


@pytest.mark.parametrize('path', ['../escape', '/tmp/escape', 'a/../../b', 'a//b', 'a/./b',
                                  'a\\b', '', 'a\x00b', '.pending-secret/file'])
def test_rejects_traversal_and_reserved_paths(store, path):
    for operation in [lambda: store.create(path, {'bad': True}), lambda: store.get(path),
                      lambda: store.delete(path), lambda: store.read_range(path, 0, 1)]:
        with pytest.raises(ValueError):
            operation()


def test_symlink_files_and_directories_are_never_followed(store, tmp_path):
    secret = tmp_path/'outside.json'
    secret.write_text('{"private": true}')
    (store.root/'link.json').symlink_to(secret)
    (store.root/'directory').symlink_to(tmp_path, target_is_directory=True)
    for operation in [lambda: store.get('link.json'), lambda: store.create('link.json', {}),
                      lambda: store.delete('link.json'), lambda: store.paths(''),
                      lambda: store.create('directory/escaped.json', {})]:
        with pytest.raises((ValueError, OSError)):
            operation()
    assert secret.read_text() == '{"private": true}'
    assert not (tmp_path/'escaped.json').exists()
    root_link = tmp_path/'root-link'
    root_link.symlink_to(store.root, target_is_directory=True)
    with pytest.raises(ValueError):
        LocalFileStore(root_link)


def test_delete_never_recurses_and_failed_publish_stays_invisible(store):
    store.create('directory/file.json', {})
    with pytest.raises(ValueError):
        store.delete('directory')
    def failing_writer(destination):
        destination.write(b'partial')
        raise RuntimeError('interrupted before publish')
    with pytest.raises(RuntimeError):
        store._publish('directory/partial.json', failing_writer)
    assert store.get('directory/partial.json') is None
    assert store.paths('directory/') == ['directory/file.json']
    assert all(not path.name.startswith('.pending-') for path in store.root.rglob('*'))


def test_missing_json_returns_none_and_prefix_matches_blob_semantics(store):
    assert store.get('missing/path.json') is None
    store.create('a/result-1.json', {'n': 1})
    store.create('a/result-2.json', {'n': 2})
    store.create('b/result.json', {})
    assert store.paths('a/result-') == ['a/result-1.json', 'a/result-2.json']


def test_listing_ignores_unpublished_temp_files_before_stat(store, monkeypatch):
    temporary = store.root/'.pending-concurrent-write'
    temporary.write_bytes(b'not published')
    original_stat = os.stat
    def assert_no_pending_stat(path, *args, **kwargs):
        if path == temporary.name:
            pytest.fail('A concurrent temporary file must not be statted.')
        return original_stat(path, *args, **kwargs)
    monkeypatch.setattr(os, 'stat', assert_no_pending_stat)
    assert store.paths('') == []


def test_listing_tolerates_file_deleted_after_enumeration(store, monkeypatch):
    store.create('jobs/disappearing.json', {})
    store.create('jobs/remaining.json', {})
    original_stat = os.stat
    def delete_before_stat(path, *args, **kwargs):
        if path == 'disappearing.json' and kwargs.get('dir_fd') is not None:
            os.unlink(path, dir_fd=kwargs['dir_fd'])
        return original_stat(path, *args, **kwargs)
    monkeypatch.setattr(os, 'stat', delete_before_stat)
    assert store.paths('jobs/') == ['jobs/remaining.json']
