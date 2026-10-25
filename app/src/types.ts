// Result contract for the comparison view (AH-01 / AH-04).
// Every measured number is `number | null`: null means "not recorded" and is
// rendered as unknown, never as zero.

export type MethodId = "whole" | "tracer";

/** Seconds relative to the start of the selected source interval. */
export interface Interval {
  start: number;
  end: number;
}

export interface Usage {
  calls: number | null;
  inputTokens: number | null;
  outputTokens: number | null;
  totalTokens: number | null;
  latencySeconds: number | null;
}

export interface UsagePhase {
  label: string;
  usage: Usage;
  note?: string;
}

export interface ModelCallRecord {
  role: string;
  calls: number;
  totalTokens: number | null;
}

export type ResultStatus = "answered" | "cannot_answer" | "failed" | "not_run";

export interface MethodResult {
  status: ResultStatus;
  /** "illustrative" text was authored from saved summaries, not exported from a run. */
  answerSource: "model" | "illustrative";
  answer: string | null;
  /** Intervals the answer cites, source-relative. */
  cited: Interval[];
  /** What the answering model was actually given, as opposed to the whole source. */
  returned: { interval: Interval; label: string; kind: "video" | "captions" }[];
  /** Short plain statement of what the model received. */
  received: string;
  settings: { label: string; value: string }[];
  phases: UsagePhase[];
  records: ModelCallRecord[];
  /** Explains why a status is not "answered". */
  reason?: string;
  usageNote?: string;
}

export interface Question {
  id: string;
  text: string;
  /** Only the generated answers are model output; a reference stays separate. */
  reference: null | { answer: string; author: string };
  fixture: boolean;
  results: Record<MethodId, MethodResult>;
}

export interface Source {
  title: string;
  publisher: string;
  url: string;
  youtubeId: string;
  durationSeconds: number;
  /** Offset of the selected interval inside the original file, in seconds. */
  offsetSeconds: number;
  sha256: string;
  fictional: boolean;
}

export interface Run {
  kind: "saved";
  model: string;
  date: string;
  source: Source;
  questions: Question[];
  notes: string[];
}
