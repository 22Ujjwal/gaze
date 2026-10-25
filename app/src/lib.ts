import type { Interval, MethodResult, Usage } from "./types";

export const UNKNOWN = "Not recorded";

export function formatTime(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

export function formatRange(i: Interval): string {
  return `${formatTime(i.start)}–${formatTime(i.end)}`;
}

export function formatTokens(n: number | null): string {
  return n === null ? UNKNOWN : n.toLocaleString("en-US");
}

export function formatSeconds(n: number | null): string {
  return n === null ? UNKNOWN : `${n.toFixed(1)} s`;
}

/** Sums values; one unknown makes the total unknown rather than undercounting. */
export function sumKnown(values: (number | null)[]): number | null {
  let total = 0;
  for (const v of values) {
    if (v === null) return null;
    total += v;
  }
  return total;
}

export function totalUsage(usages: Usage[]): Usage {
  return {
    calls: sumKnown(usages.map((u) => u.calls)),
    inputTokens: sumKnown(usages.map((u) => u.inputTokens)),
    outputTokens: sumKnown(usages.map((u) => u.outputTokens)),
    totalTokens: sumKnown(usages.map((u) => u.totalTokens)),
    latencySeconds: sumKnown(usages.map((u) => u.latencySeconds)),
  };
}

export const NO_USAGE: Usage = {
  calls: null,
  inputTokens: null,
  outputTokens: null,
  totalTokens: null,
  latencySeconds: null,
};

export type PreviewState = "saved" | "failed" | "unknown_usage";

/** Lets a presenter show how failure and unknown usage render, without a live run. */
export function applyPreview(result: MethodResult, preview: PreviewState): MethodResult {
  if (preview === "saved" || result.status === "not_run") return result;
  if (preview === "failed") {
    return {
      ...result,
      status: "failed",
      answer: null,
      cited: [],
      reason:
        "Preview of a failed run. A model call returned an error before an answer was produced; nothing below is a result.",
    };
  }
  return {
    ...result,
    phases: result.phases.map((p) => ({ ...p, usage: NO_USAGE })),
    records: result.records.map((r) => ({ ...r, totalTokens: null })),
    usageNote: "Preview: the provider did not report usage counters for this run.",
  };
}

/** Builds a YouTube watch URL at a source-relative time, honoring the interval offset. */
export function watchUrl(base: string, offset: number, relative: number): string {
  const url = new URL(base);
  url.searchParams.set("t", `${Math.floor(offset + relative)}s`);
  return url.toString();
}
