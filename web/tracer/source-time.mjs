/** Exact manifest intervals, not rounded minute indices. */
export function binAt(bins, seconds) {
  if (!bins.length || !Number.isFinite(seconds)) return -1;
  if (seconds <= bins[0].start_seconds) return 0;
  const index = bins.findIndex(bin => seconds >= bin.start_seconds && seconds < bin.end_seconds);
  if (index >= 0) return index;
  return seconds >= bins.at(-1).end_seconds ? bins.length - 1 : -1;
}

export function elapsed(seconds) {
  const centiseconds = Math.round(Math.max(0, Number(seconds) || 0) * 100);
  const minutes = Math.floor(centiseconds / 6000);
  const remainder = centiseconds % 6000;
  const rendered = remainder % 100 === 0
    ? String(remainder / 100).padStart(2, '0')
    : (remainder / 100).toFixed(2).padStart(5, '0');
  return `${String(minutes).padStart(2, '0')}:${rendered}`;
}
