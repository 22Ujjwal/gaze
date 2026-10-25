import { NO_USAGE } from "./lib";
import type { MethodResult, Run, Usage } from "./types";

// Measured values come from the saved run recorded in web/demo.json
// (mahaspital-argon-20261025 and mahaspital-whole-argon-20261025-v2).
// Answer text is "illustrative": written from the saved segment summaries,
// not exported from the model. Replace it with an export cleared for sharing.

const DURATION = 218.87;

const u = (p: Partial<Usage>): Usage => ({ ...NO_USAGE, ...p });

const clipCaptions = [
  { start: 0, end: 60 },
  { start: 60, end: 120 },
  { start: 120, end: 180 },
  { start: 180, end: DURATION },
].map((interval, i) => ({
  interval,
  label: `Caption of minute clip ${i + 1}`,
  kind: "captions" as const,
}));

const wholeSettings = [
  { label: "Model", value: "gemini-4-argon" },
  { label: "Transport", value: "Gemini Files API, one upload" },
  { label: "Source sent", value: "Complete 3:39 file with audio, 14.42 MB, not trimmed or transcoded" },
  { label: "Sampling", value: "Static video, 1 frame per second" },
  { label: "Media resolution", value: "Medium" },
  { label: "Thinking", value: "Medium, output capped at 8,192 tokens" },
];

const tracerSettings = [
  { label: "Model", value: "gemini-4-argon for perception, report, question agent and video tool" },
  { label: "Clips", value: "Four 1-minute clips; the last is the 38.87 s remainder" },
  { label: "Audio", value: "Retained in every clip" },
  { label: "Raw video", value: "Uploaded to the Files API only when the agent asks; 1 upload, deletion request accepted, not independently verified" },
  { label: "TRACER revision", value: "e19c9a2, upstream prompts for perception and viewer" },
];

const wholeQ1: MethodResult = {
  status: "answered",
  answerSource: "illustrative",
  answer:
    "A light-up mask is placed on a character’s face while staff hold the character, in the second minute of the sketch.",
  cited: [{ start: 60, end: 120 }],
  returned: [
    {
      interval: { start: 0, end: DURATION },
      label: "Complete video with audio, one request",
      kind: "video",
    },
  ],
  received:
    "The complete selected interval in one request. That is the full input, not a guarantee that every frame was inspected.",
  settings: wholeSettings,
  phases: [
    {
      label: "Question (one generation)",
      usage: u({ calls: 1, inputTokens: 23205, outputTokens: 1231, totalTokens: 24436, latencySeconds: 27.249 }),
      note: "No preprocessing: nothing is indexed before the question.",
    },
  ],
  records: [{ role: "Generation", calls: 1, totalTokens: 24436 }],
  usageNote: "A separate token-count preflight ran before the generation and is not part of these totals.",
};

const tracerQ1: MethodResult = {
  status: "answered",
  answerSource: "illustrative",
  answer:
    "A light-up mask is placed on a character’s face in the clip from 1:00 to 2:00. Staff are holding the character, and the scene then cuts to a conversation.",
  cited: [{ start: 60, end: 120 }],
  returned: clipCaptions,
  received:
    "A caption for every minute clip, the timeline and the hourly report. The agent opened one raw clip through the video tool; the saved export does not record which minute.",
  settings: tracerSettings,
  phases: [
    {
      label: "Preprocessing (perception and report)",
      usage: u({ calls: 5, totalTokens: 32868 }),
      note: "Paid once, before the first question can be answered.",
    },
    {
      label: "Questions 1 and 2 (agent and video tool)",
      usage: u({ calls: 5, totalTokens: 66744 }),
      note: "Both saved questions ran in one session; counters were not split per question.",
    },
  ],
  records: [
    { role: "Perception", calls: 4, totalTokens: 29604 },
    { role: "Report", calls: 1, totalTokens: 3264 },
    { role: "Question agent", calls: 4, totalTokens: 37599 },
    { role: "Video inspection", calls: 1, totalTokens: 29145 },
  ],
  usageNote:
    "Input and output tokens were not exported per phase, and latency was not recorded. Dollar cost is unverified.",
};

const wholeNotRun: MethodResult = {
  status: "not_run",
  answerSource: "model",
  answer: null,
  cited: [],
  returned: [],
  received: "",
  settings: wholeSettings,
  phases: [],
  records: [],
  reason:
    "The saved whole-video baseline answered one question. Running both methods on every frozen question is tracked in AH-06.",
};

const tracerQ2: MethodResult = {
  ...tracerQ1,
  answer:
    "Yes. The final partial clip, from 3:00 to 3:39 (38.87 s), shows staff exercising, then a title card and end screen.",
  cited: [{ start: 180, end: DURATION }],
  phases: [
    {
      label: "This question",
      usage: NO_USAGE,
      note: "Counted with question 1 in the saved export. Preprocessing is shown once, on question 1.",
    },
  ],
  records: [],
  usageNote: "Per-question counters for this run were not recorded.",
};

const cannotAnswer = (method: "whole" | "tracer"): MethodResult => ({
  status: "cannot_answer",
  answerSource: "illustrative",
  answer:
    "The footage shows no blood pressure reading and no patient chart was supplied, so this cannot be answered from the source.",
  cited: [],
  returned: method === "whole" ? wholeQ1.returned : clipCaptions,
  received: method === "whole" ? wholeQ1.received : tracerQ1.received,
  settings: method === "whole" ? wholeSettings : tracerSettings,
  phases: [{ label: "This question", usage: NO_USAGE }],
  records: [],
  reason: "A refusal is a valid result. Unobservable findings are not forced into a positive or negative label.",
  usageNote: "Fixture: no run was made for this question.",
});

export const run: Run = {
  kind: "saved",
  model: "gemini-4-argon",
  date: "25 October 2026",
  source: {
    title: "MAHAspital – SNL",
    publisher: "Saturday Night Live",
    url: "https://www.youtube.com/watch?v=FUBVuvstPCs",
    youtubeId: "FUBVuvstPCs",
    durationSeconds: DURATION,
    offsetSeconds: 0,
    sha256: "7ab9c162fbea649a2b6ad55fb803fbdae97f02662cae2fa330508cf9314aa421",
    fictional: true,
  },
  questions: [
    {
      id: "q1",
      text: "What is placed on a character’s face, and when?",
      reference: null,
      fixture: false,
      results: { whole: wholeQ1, tracer: tracerQ1 },
    },
    {
      id: "q2",
      text: "Is there an end card, and how much footage follows the last full minute?",
      reference: null,
      fixture: false,
      results: { whole: wholeNotRun, tracer: tracerQ2 },
    },
    {
      id: "q3",
      text: "What was the character’s blood pressure at 2:30?",
      reference: null,
      fixture: true,
      results: { whole: cannotAnswer("whole"), tracer: cannotAnswer("tracer") },
    },
  ],
  notes: [
    "The source is fictional, edited comedy with several characters. TRACER assumes one continuous bedside view.",
    "These are different prompts and different work: totals are not a matched accuracy or cost comparison.",
    "Token counts are provider-reported. Dollar cost is unverified. Accuracy has not been measured.",
  ],
};
