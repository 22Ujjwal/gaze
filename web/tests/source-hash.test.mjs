import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { hashSource } from "../analyze/source-hash.mjs";

test("source identity matches SHA-256 across chunk boundaries without reading whole file", async () => {
  const data = Buffer.alloc(9 * 1024 * 1024 + 13, 71);
  const blob = new Blob([data]);
  blob.arrayBuffer = () => { throw new Error("whole-file allocation forbidden"); };
  const progress = [];
  assert.equal(await hashSource(blob, { onProgress: value => progress.push(value) }), createHash("sha256").update(data).digest("hex"));
  assert.equal(progress.length, 3);
  assert.equal(progress.at(-1), 1);
});

test("changing source cancels hash instead of assigning previous file identity", async () => {
  let cancelled = false;
  assert.equal(await hashSource(new Blob([Buffer.alloc(8 * 1024 * 1024)]), {
    cancelled: () => cancelled,
    onProgress: () => { cancelled = true; },
  }), null);
});
