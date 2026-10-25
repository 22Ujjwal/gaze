import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex } from "@noble/hashes/utils.js";

// Bound memory while identifying the exact source, including multi-GB recordings.
export async function hashSource(file, { onProgress, cancelled = () => false } = {}) {
  const hash = sha256.create();
  const chunkBytes = 4 * 1024 * 1024;
  for (let offset = 0; offset < file.size; offset += chunkBytes) {
    if (cancelled()) return null;
    hash.update(new Uint8Array(await file.slice(offset, offset + chunkBytes).arrayBuffer()));
    onProgress?.(Math.min(offset + chunkBytes, file.size) / file.size);
  }
  return cancelled() ? null : bytesToHex(hash.digest());
}
