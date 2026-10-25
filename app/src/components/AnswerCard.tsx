import { formatRange } from "../lib";
import type { MethodId, MethodResult } from "../types";

export const METHODS: Record<MethodId, { name: string; line: string }> = {
  whole: { name: "Whole video", line: "The complete interval in one request" },
  tracer: { name: "TRACER + Argon", line: "Minute clips, timeline, then an agent with tools" },
};

interface Props {
  method: MethodId;
  result: MethodResult;
  onSeek: (relativeSeconds: number) => void;
}

const STATUS_LABEL: Record<MethodResult["status"], string> = {
  answered: "Answered",
  cannot_answer: "Cannot answer from this source",
  failed: "Run failed",
  not_run: "Not run",
};

export function AnswerCard({ method, result, onSeek }: Props) {
  const { name, line } = METHODS[method];
  return (
    <article className={`answer answer-${method} is-${result.status}`}>
      <header className="answer-head">
        <h2>
          <span className="swatch" aria-hidden="true" />
          {name}
        </h2>
        <span className={`status status-${result.status}`}>{STATUS_LABEL[result.status]}</span>
      </header>
      <p className="answer-line">{line}</p>

      {result.answer ? (
        <p className="answer-text">{result.answer}</p>
      ) : (
        <p className="answer-empty">{result.reason}</p>
      )}

      {result.answer && result.status === "cannot_answer" && result.reason && (
        <p className="answer-note">{result.reason}</p>
      )}

      {result.cited.length > 0 && (
        <div className="chips" aria-label="Cited footage">
          {result.cited.map((c) => (
            <button key={c.start} type="button" className="chip" onClick={() => onSeek(c.start)}>
              <span className="chip-play" aria-hidden="true" />
              {formatRange(c)}
            </button>
          ))}
        </div>
      )}

      {result.answer && result.answerSource === "illustrative" && (
        <p className="provenance">
          Illustrative text, written from the saved segment summaries. Replace with a cleared export.
        </p>
      )}
    </article>
  );
}
