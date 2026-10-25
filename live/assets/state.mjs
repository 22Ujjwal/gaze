import { marked } from './marked.esm.js';
import createDOMPurify from './purify.es.mjs';

export const terminalStatuses = new Set(['completed', 'incomplete', 'failed', 'interrupted']);

/** Render untrusted model Markdown. Only locally constructed buttons can seek video. */
export function renderAnalysis(container, markdown, { durationSeconds, onTimestamp } = {}) {
  const document = container.ownerDocument;
  const window = document.defaultView;
  const purifier = createDOMPurify(window);
  const fragment = purifier.sanitize(marked.parse(String(markdown ?? ''), { async: false, gfm: true }), {
    ALLOWED_TAGS: ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'ul', 'ol', 'li', 'strong', 'em',
      'blockquote', 'code', 'pre', 'br', 'hr', 'a', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'del'],
    ALLOWED_ATTR: ['href', 'title', 'start'],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    RETURN_DOM_FRAGMENT: true,
  });

  // Evidence links must be explicit web URLs. Images, active content and all
  // model-provided styles/handlers were removed before the fragment is attached.
  for (const link of fragment.querySelectorAll('a')) {
    let url;
    try { url = new URL(link.getAttribute('href') || ''); } catch { /* Relative/invalid links become text. */ }
    if (!url || !['https:', 'http:'].includes(url.protocol) || url.username || url.password) {
      link.replaceWith(...link.childNodes);
      continue;
    }
    link.href = url.href;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
  }

  if (typeof onTimestamp === 'function') {
    const walker = document.createTreeWalker(fragment, window.NodeFilter.SHOW_TEXT);
    const textNodes = [];
    while (walker.nextNode()) {
      if (!walker.currentNode.parentElement?.closest('a,code,pre')) textNodes.push(walker.currentNode);
    }
    for (const node of textNodes) {
      const parts = timestampParts(node.textContent, durationSeconds);
      if (!parts.some(part => typeof part.seconds === 'number')) continue;
      const replacement = document.createDocumentFragment();
      for (const part of parts) {
        if (typeof part.seconds !== 'number') replacement.append(document.createTextNode(part.text));
        else {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'timestamp';
          button.textContent = part.text;
          button.setAttribute('aria-label', `Seek source video to ${part.text}`);
          button.addEventListener('click', () => onTimestamp(part.seconds));
          replacement.append(button);
        }
      }
      node.replaceWith(replacement);
    }
  }
  container.replaceChildren(fragment);
}

export function isTerminal(status) {
  return terminalStatuses.has(status);
}

export function savedInput(result) {
  if (!result || !['general', 'fictional', 'synthetic'].includes(result.media_kind)) return null;
  // Missing is different from a deliberately empty optional question.
  if (!Object.hasOwn(result, 'question') || (result.question !== null && typeof result.question !== 'string')) return null;
  return { media_kind: result.media_kind, question: result.question ?? '' };
}

export function counter(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
    ? new Intl.NumberFormat('en-US').format(value) : 'Not reported';
}

export function formatBytes(bytes) {
  return `${(bytes / 1024 / 1024).toFixed(2)} MiB`;
}

export function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Duration unavailable';
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

export function timestampParts(text, durationSeconds) {
  // Return text and timestamp tokens, never HTML. A renderer must use textContent.
  const parts = [];
  // Elapsed MM:SS can exceed 99 minutes. Bound the entire token so malformed
  // time chains cannot become valid seek links by matching only their suffix.
  const pattern = /(?<![\w:.])(?:(\d+):)?(\d+):(\d{2})(?:\.(\d+))?\b(?!:|\.\d)/g;
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    const hours = Number(match[1] || 0);
    const minutes = Number(match[2]);
    const seconds = Number(match[3]);
    const fraction = Number(`0.${match[4] || '0'}`);
    const at = hours * 3600 + minutes * 60 + seconds + fraction;
    if (seconds >= 60 || (match[1] && minutes >= 60) || !Number.isFinite(durationSeconds) || at > durationSeconds) continue;
    if (match.index > cursor) parts.push({ text: text.slice(cursor, match.index) });
    parts.push({ text: match[0], seconds: at });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor) });
  return parts;
}

export function cleanupLabel(cleanup) {
  if (!cleanup || typeof cleanup !== 'object') return 'Not reported';
  if (cleanup.error) return 'Deletion failed — inspect JSON';
  if (cleanup.deletion_verified === true) return 'Deletion verified';
  if (cleanup.api_accepted === true) return 'Deletion accepted; not verified';
  if (cleanup.attempted === false) return 'Not attempted';
  if (cleanup.attempted === true) return 'Attempted; acceptance unconfirmed';
  return 'Not reported';
}

export function resultWarnings(payload) {
  const warnings = [];
  if (payload.status !== 'completed') warnings.push(`This run is ${payload.status || 'of unknown status'}. Treat any answer below as incomplete.`);
  const result = payload.result || {};
  if (payload.status === 'completed' && result.status && result.status !== 'completed') warnings.push(`The saved analyzer outcome is ${result.status}. Inspect the JSON before treating this as a completed analysis.`);
  if (result.file_cleanup?.error) warnings.push('The provider file deletion failed. Inspect the JSON cleanup record.');
  if (result.recording_errors > 0) warnings.push('Some trace recording failed. This result has incomplete audit records.');
  return warnings;
}
