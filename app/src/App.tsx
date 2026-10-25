import { useRef, useState } from "react";
import { AnswerCard } from "./components/AnswerCard";
import { Comparison } from "./components/Comparison";
import { Player, type PlayerHandle } from "./components/Player";
import { Timeline } from "./components/Timeline";
import { run } from "./data";
import { applyPreview, type PreviewState } from "./lib";
import type { MethodId, Question } from "./types";

const PREVIEWS: { id: PreviewState; label: string }[] = [
  { id: "saved", label: "Saved run" },
  { id: "failed", label: "Failed run" },
  { id: "unknown_usage", label: "Usage unknown" },
];

export function App() {
  const [qid, setQid] = useState(run.questions[0].id);
  const [preview, setPreview] = useState<PreviewState>("saved");
  const [current, setCurrent] = useState<number | null>(null);
  const player = useRef<PlayerHandle>(null);

  const base = run.questions.find((q) => q.id === qid) as Question;
  const question: Question = {
    ...base,
    results: {
      whole: applyPreview(base.results.whole, preview),
      tracer: applyPreview(base.results.tracer, preview),
    },
  };

  const seek = (t: number) => {
    const clamped = Math.min(Math.max(0, t), run.source.durationSeconds);
    setCurrent(clamped);
    player.current?.seek(clamped);
  };

  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="bar">
        <a className="brand" href="/" aria-label="Argon Hospital">
          <img src="/mark.svg" alt="" width="26" height="26" />
          Argon Hospital
        </a>
        <div className="bar-right">
          <span className="pill pill-saved" title="Nothing on this page calls a model">
            <span className="dot" aria-hidden="true" />
            Saved run, not live
          </span>
          <a className="btn" href="https://github.com/Ali-Maq/argon-hospital" target="_blank" rel="noopener noreferrer">
            Repository
          </a>
        </div>
      </header>

      <main id="main">
        <section className="intro" aria-labelledby="question">
          <div>
            <h1 id="question" key={question.id}>
              {question.text}
            </h1>
            <div className="tabs" role="tablist" aria-label="Questions">
              {run.questions.map((q, i) => (
                <button
                  key={q.id}
                  role="tab"
                  type="button"
                  aria-selected={q.id === qid}
                  className="tab"
                  onClick={() => {
                    setQid(q.id);
                    setCurrent(null);
                  }}
                >
                  Question {i + 1}
                  {q.fixture && <span className="tab-tag">Fixture</span>}
                </button>
              ))}
            </div>
          </div>
          <p className="lede">
            Two methods answered from the same fictional footage. Click any time range to jump the video to it. Each
            answer shows what the model was given, what it cited, and what the run measured.
          </p>
        </section>

        <section className="stage" aria-label="Footage and answers">
          <div className="stage-left">
            <Player ref={player} source={run.source} current={current} />
            <Timeline duration={run.source.durationSeconds} results={question.results} onSeek={seek} />
          </div>
          <div className="stage-right" key={question.id}>
            {(["whole", "tracer"] as MethodId[]).map((m) => (
              <AnswerCard key={m} method={m} result={question.results[m]} onSeek={seek} />
            ))}
          </div>
        </section>

        <section className="compare" aria-labelledby="compare-h">
          <div className="compare-head">
            <h2 id="compare-h">Compare the methods</h2>
            <p>Inputs, settings and measured usage, side by side. Unknown stays unknown.</p>
          </div>
          <Comparison question={question} />

          <div className="preview" role="group" aria-label="Preview a result state">
            <span>Preview how a state renders</span>
            <div className="seg">
              {PREVIEWS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={preview === p.id}
                  onClick={() => setPreview(p.id)}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="foot">
        <ul>
          {run.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
        <p>
          Source{" "}
          <a href={run.source.url} target="_blank" rel="noopener noreferrer">
            {run.source.title}
          </a>
          , SHA-256 <span className="mono">{run.source.sha256.slice(0, 12)}…</span>. Run of {run.date} with{" "}
          <span className="mono">{run.model}</span>. A scene-analysis pilot, not clinical validation.
        </p>
      </footer>
    </>
  );
}
