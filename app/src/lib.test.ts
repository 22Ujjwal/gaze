import { describe, expect, it } from "vitest";
import { applyPreview, formatRange, formatTime, sumKnown, totalUsage, watchUrl } from "./lib";
import { run } from "./data";

describe("formatting", () => {
  it("formats the trailing partial minute", () => {
    expect(formatTime(218.87)).toBe("3:39");
    expect(formatRange({ start: 180, end: 218.87 })).toBe("3:00–3:39");
  });
});

describe("unknown stays unknown", () => {
  it("does not treat null as zero", () => {
    expect(sumKnown([1, null, 3])).toBeNull();
    expect(sumKnown([1, 2, 3])).toBe(6);
  });
  it("totals usage and keeps unknown fields unknown", () => {
    const t = totalUsage([
      { calls: 1, inputTokens: null, outputTokens: 5, totalTokens: 10, latencySeconds: 1 },
      { calls: 2, inputTokens: 4, outputTokens: 5, totalTokens: 10, latencySeconds: null },
    ]);
    expect(t.calls).toBe(3);
    expect(t.inputTokens).toBeNull();
    expect(t.latencySeconds).toBeNull();
  });
});

describe("seeking", () => {
  it("applies the interval offset so a selection not at zero seeks correctly", () => {
    const url = watchUrl("https://www.youtube.com/watch?v=abc", 90, 61.4);
    expect(new URL(url).searchParams.get("t")).toBe("151s");
  });
});

describe("saved run fixture", () => {
  it("covers a trailing partial minute and an unanswered question", () => {
    const partial = run.questions.some((q) =>
      Object.values(q.results).some((r) => r.cited.some((c) => c.end === run.source.durationSeconds)),
    );
    const unanswered = run.questions.some((q) => q.results.tracer.status === "cannot_answer");
    expect(partial).toBe(true);
    expect(unanswered).toBe(true);
  });
  it("never reports measured totals above what the saved run recorded", () => {
    const q1 = run.questions[0];
    const whole = totalUsage(q1.results.whole.phases.map((p) => p.usage));
    expect(whole.totalTokens).toBe(24436);
  });
  it("failed preview removes the answer", () => {
    const r = applyPreview(run.questions[0].results.tracer, "failed");
    expect(r.status).toBe("failed");
    expect(r.answer).toBeNull();
  });
  it("keeps references separate: none is attached yet", () => {
    expect(run.questions.every((q) => q.reference === null)).toBe(true);
  });
});
