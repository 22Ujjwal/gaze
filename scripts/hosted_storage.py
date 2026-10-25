"""Create-only private Blob records: collisions fail closed, never overwrite jobs."""
import json
import os
import re
from urllib.parse import quote

from vercel import blob as errors
from vercel.blob import sync as blob


class BlobStore:
    def _url(self, path):
        store = os.environ.get("BLOB_STORE_ID", "").removeprefix("store_")
        if not store:
            token = os.environ.get("BLOB_READ_WRITE_TOKEN") or os.environ.get("VERCEL_BLOB_READ_WRITE_TOKEN", "")
            match = re.match(r"^vercel_blob_rw_([A-Za-z0-9]+)_", token)
            if not match:
                raise ValueError("Blob store credentials are not configured.")
            store = match.group(1)
        # Bypass negative CDN caching while polling newly created state records.
        return f"https://{store.lower()}.private.blob.vercel-storage.com/{quote(path, safe='/')}?cache=0"

    def get(self, path):
        try:
            return json.loads(blob.get_blob(self._url(path), access="private").body)
        except errors.BlobNotFoundError:
            return None

    def create(self, path, value):
        try:
            blob.put_blob(path, json.dumps(value).encode(), access="private",
                          content_type="application/json", add_random_suffix=False,
                          allow_overwrite=False, cache_control_max_age=60)
            return True
        except errors.BlobError:
            # An uncertain PUT may have succeeded. Never retry its side effect.
            if self.get(path) is not None:
                return False
            raise

    def paths(self, prefix):
        return [item.pathname for item in blob.query_blobs(prefix=prefix)]

    def download(self, path, destination, max_bytes):
        size = 0
        with blob.stream_blob(self._url(path), access="private") as response:
            with destination.open("wb") as output:
                for chunk in response:
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError("Upload exceeds the permitted size.")
                    output.write(chunk)
        return size

    def delete(self, path):
        try:
            blob.delete_blob(path)
        except errors.BlobNotFoundError:
            pass

    def put_file(self, path, source, content_type):
        """Create an immutable binary artifact, never replace another attempt."""
        with source.open('rb') as stream:
            blob.put_blob(path, stream, access='private', content_length=source.stat().st_size,
                          content_type=content_type, add_random_suffix=False,
                          allow_overwrite=False, cache_control_max_age=60)

    def read_range(self, path, start, end):
        """Return a bounded range without exposing private Blob URLs to browsers."""
        output, position = bytearray(), 0
        with blob.stream_blob(self._url(path), access='private') as response:
            for chunk in response:
                after = position + len(chunk)
                if after > start:
                    output.extend(chunk[max(0, start-position):max(0, min(len(chunk), end+1-position))])
                position = after
                if position > end:
                    break
        if len(output) != end-start+1:
            raise ValueError('Stored media length differs from its manifest.')
        return bytes(output)
