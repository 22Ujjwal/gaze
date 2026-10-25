import { hashSource } from '../analyze/source-hash.mjs';

// Files stay in the browser. A different encoding may share timestamps, but its
// alignment cannot be established from the filename or duration alone.
export function createLocalRecording({ input, status, useUnverified, onReset, onReady }) {
  let sourceHash = null;
  let revision = 0;
  let pendingFile = null;
  let objectUrl = null;

  function reset() {
    revision += 1;
    pendingFile = null;
    useUnverified.hidden = true;
    onReset();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }

  function clear() {
    reset();
    input.value = '';
    status.textContent = 'Choose a recording from this device. Nothing is uploaded.';
  }

  function bind(file, verified) {
    pendingFile = null;
    useUnverified.hidden = true;
    objectUrl = URL.createObjectURL(file);
    status.textContent = verified
      ? 'Exact source match. Stays on this device.'
      : 'Different source copy · alignment unverified. Stays on this device.';
    onReady(objectUrl, { verified });
  }

  input.addEventListener('change', async () => {
    const file = input.files?.[0];
    reset();
    const current = revision;
    if (!file) {
      status.textContent = 'Choose a recording from this device. Nothing is uploaded.';
      return;
    }
    status.textContent = 'Checking source · 0%. Nothing is uploaded.';
    try {
      const digest = await hashSource(file, {
        cancelled: () => revision !== current,
        onProgress: fraction => {
          if (revision === current) {
            status.textContent = `Checking source · ${Math.round(fraction * 100)}%. Nothing is uploaded.`;
          }
        },
      });
      if (revision !== current || digest === null) return;
      if (sourceHash && digest === sourceHash) {
        bind(file, true);
      } else {
        pendingFile = file;
        status.textContent = 'This file does not match the saved source. Its timeline alignment is unverified.';
        useUnverified.hidden = false;
      }
    } catch {
      if (revision !== current) return;
      pendingFile = null;
      useUnverified.hidden = true;
      status.textContent = 'Could not read this recording. Choose the file again.';
    }
  });

  useUnverified.textContent = 'Use this copy · alignment unverified';
  useUnverified.hidden = true;
  useUnverified.addEventListener('click', () => {
    if (pendingFile) bind(pendingFile, false);
  });

  return {
    selectSource(source) {
      clear();
      sourceHash = /^[a-f0-9]{64}$/i.test(source?.sha256 || '')
        ? source.sha256.toLowerCase() : null;
    },
    clear,
  };
}
