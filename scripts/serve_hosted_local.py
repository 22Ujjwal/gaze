"""Serve the existing demo on loopback with a verified original and local state.

This server only queues jobs and serves saved progress/media. Start the separate
hosted_worker with the same store directory to execute model and extraction work.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from flask import abort, send_file

from api.handler import create_app
from scripts.hosted_worker import VerifiedSource

ORIGIN = 'http://127.0.0.1:8100'


def create_local_app(source, store, *, web_root=None, config=None, client_factory=None):
    root = Path(web_root or Path(__file__).resolve().parents[1]/'web'/'dist').resolve(strict=True)
    if not (root/'index.html').is_file():
        raise ValueError('Build web/dist before starting the local demo.')
    kwargs = {'store': store, 'config': {**(config or {}), 'ORIGIN': ORIGIN,
        'COOKIE_SECURE': False, 'EXECUTE_WORKER_JOBS': False,
        'LOCAL_SOURCE': {'filename': source.path.name, 'size_bytes': source.size_bytes, 'sha256': source.sha256}}}
    if client_factory is not None:
        kwargs['client_factory'] = client_factory
    app = create_app(**kwargs)

    @app.get('/')
    @app.get('/<path:filename>')
    def website(filename='index.html'):
        if filename == 'api' or filename.startswith('api/'):
            abort(404)
        target = (root/filename).resolve()
        if target.is_dir():
            target = (target/'index.html').resolve()
        if not target.is_relative_to(root) or not target.is_file():
            abort(404)
        return send_file(target)

    return app


def main(argv=None):
    from scripts.hosted_local_storage import LocalFileStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--size-bytes', type=int, required=True)
    parser.add_argument('--store-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    source = VerifiedSource(args.source, args.sha256, args.size_bytes)
    app = create_local_app(source, LocalFileStore(args.store_dir))
    if not app.config['SECRET'] or not app.config['ACCESS']:
        raise ValueError('Load the existing private demo configuration before starting the local server.')
    # No public bind, debugger, reloader or model loop in the browser server.
    app.run(host='127.0.0.1', port=8100, debug=False, use_reloader=False, threaded=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
