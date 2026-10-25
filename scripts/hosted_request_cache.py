"""Request-local cache for private JSON state; never cache media or credentials.

Writes still reach the create-only store. Cache entries are invalidated even when
an operation raises, because a remote write may have succeeded before its error.
"""
from copy import deepcopy

from flask import g, has_request_context, request


class RequestCachedStore:
    def __init__(self, store):
        self.store = store
        self._cache_key = object()

    def _cache(self):
        if not has_request_context():
            return None
        current = request._get_current_object()
        scope = getattr(g, '_argon_state_cache', None)
        # An application context can outlive a request (for example in tests).
        if scope is None or scope['request'] is not current:
            scope = {'request': current, 'stores': {}}
            g._argon_state_cache = scope
        return scope['stores'].setdefault(self._cache_key, {'get': {}, 'paths': {}})

    def get(self, path):
        cache = self._cache()
        if cache is None:
            return self.store.get(path)
        if path not in cache['get']:
            cache['get'][path] = deepcopy(self.store.get(path))
        return deepcopy(cache['get'][path])

    def paths(self, prefix):
        cache = self._cache()
        if cache is None:
            return self.store.paths(prefix)
        if prefix not in cache['paths']:
            cache['paths'][prefix] = list(self.store.paths(prefix))
        return list(cache['paths'][prefix])

    def _invalidate(self, path):
        cache = self._cache()
        if cache is not None:
            cache['get'].pop(path, None)
            for prefix in list(cache['paths']):
                if path.startswith(prefix):
                    del cache['paths'][prefix]
        return cache

    def create(self, path, value):
        try:
            created = self.store.create(path, value)
        finally:
            cache = self._invalidate(path)
        if created and cache is not None:
            cache['get'][path] = deepcopy(value)
        return created

    def put_file(self, path, source, content_type):
        try:
            return self.store.put_file(path, source, content_type)
        finally:
            self._invalidate(path)

    def delete(self, path):
        try:
            return self.store.delete(path)
        finally:
            self._invalidate(path)

    def download(self, *args, **kwargs):
        return self.store.download(*args, **kwargs)

    def read_range(self, *args, **kwargs):
        return self.store.read_range(*args, **kwargs)
