import { formatRange, formatSeconds, formatTokens, totalUsage, UNKNOWN } from "../lib";
import type { MethodId, MethodResult, Question } from "../types";
import { METHODS } from "./AnswerCard";

const ORDER: MethodId[] = ["whole", "tracer"];

function Received({ r }: { r: MethodResult }) {
  if (r.status === "not_run") return <p className="muted">Not run for this question.</p>;
  return (
    <>
      <p>{r.received}</p>
      <ul className="plain">
        {r.returned.map((b) => (
          <li key={`${b.kind}-${b.interval.start}`}>
            <span className="mono">{formatRange(b.interval)}</span> {b.label}
          </li>
        ))}
      </ul>
    </>
  );
}

function Settings({ r }: { r: MethodResult }) {
  return (
    <dl className="facts">
      {r.settings.map((s) => (
        <div key={s.label}>
          <dt>{s.label}</dt>
          <dd>{s.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Usage({ r }: { r: MethodResult }) {
  if (r.status === "not_run") return <p className="muted">Not run, so nothing was measured.</p>;
  const total = totalUsage(r.phases.map((p) => p.usage));
  const unknown = (n: number | null) => (n === null ? "unknown" : "");
  return (
    <>
      <table className="usage">
        <thead>
          <tr>
            <th scope="col">Phase</th>
            <th scope="col" className="num">Calls</th>
            <th scope="col" className="num">Tokens</th>
          </tr>
        </thead>
        <tbody>
          {r.phases.map((p) => (
            <tr key={p.label}>
              <th scope="row">
                {p.label}
                {p.note && <span className="cell-note">{p.note}</span>}
              </th>
              <td className={`num ${unknown(p.usage.calls)}`}>{p.usage.calls ?? UNKNOWN}</td>
              <td className={`num ${unknown(p.usage.totalTokens)}`}>{formatTokens(p.usage.totalTokens)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">Total shown</th>
            <td className={`num ${unknown(total.calls)}`}>{total.calls ?? UNKNOWN}</td>
            <td className={`num ${unknown(total.totalTokens)}`}>{formatTokens(total.totalTokens)}</td>
          </tr>
        </tfoot>
      </table>
      <dl className="facts compact">
        <div>
          <dt>Input / output</dt>
          <dd className="mono">
            {total.inputTokens === null ? UNKNOWN : `${formatTokens(total.inputTokens)} / ${formatTokens(total.outputTokens)}`}
          </dd>
        </div>
        <div>
          <dt>Generation time</dt>
          <dd className="mono">{formatSeconds(total.latencySeconds)}</dd>
        </div>
        <div>
          <dt>Dollar cost</dt>
          <dd>Not verified</dd>
        </div>
      </dl>
      {r.usageNote && <p className="cell-note spaced">{r.usageNote}</p>}
    </>
  );
}

function Records({ r }: { r: MethodResult }) {
  if (r.status === "not_run") return <p className="muted">No model calls.</p>;
  if (r.records.length === 0)
    return <p className="muted">Not recorded for this question. Full traces are not published here.</p>;
  return (
    <>
      <ul className="plain records">
        {r.records.map((rec) => (
          <li key={rec.role}>
            <span>{rec.role}</span>
            <span className="mono">
              {rec.calls} {rec.calls === 1 ? "call" : "calls"} · {formatTokens(rec.totalTokens)}
            </span>
          </li>
        ))}
      </ul>
      <p className="cell-note spaced">
        Request and response text stays in the local run folder. Only these aggregates are published.
      </p>
    </>
  );
}

export function Comparison({ question }: { question: Question }) {
  const rows: { label: string; cell: (r: MethodResult) => JSX.Element }[] = [
    { label: "What the model received", cell: (r) => <Received r={r} /> },
    { label: "Settings", cell: (r) => <Settings r={r} /> },
    { label: "Measured usage", cell: (r) => <Usage r={r} /> },
    { label: "Model and tool records", cell: (r) => <Records r={r} /> },
  ];

  return (
    <div className="grid" role="table" aria-label="Method comparison">
      <span className="corner c1" aria-hidden="true" />
      <span className="corner c2" aria-hidden="true" />
      <span className="corner c3" aria-hidden="true" />
      <span className="corner c4" aria-hidden="true" />

      <div className="grid-row grid-head" role="row">
        <div role="columnheader" className="row-label" />
        {ORDER.map((m) => (
          <div key={m} role="columnheader" className={`col-head col-${m}`}>
            <span className="swatch" aria-hidden="true" />
            {METHODS[m].name}
          </div>
        ))}
      </div>

      {rows.map((row) => (
        <div key={row.label} className="grid-row" role="row">
          <div role="rowheader" className="row-label">
            {row.label}
          </div>
          {ORDER.map((m) => (
            <div key={m} role="cell" className="cell">
              <span className={`cell-method col-${m}`}>{METHODS[m].name}</span>
              {row.cell(question.results[m])}
            </div>
          ))}
        </div>
      ))}

      <div className="grid-row reference" role="row">
        <div role="rowheader" className="row-label">
          Human reference
        </div>
        <div role="cell" className="cell span">
          {question.reference ? (
            <p>{question.reference.answer}</p>
          ) : (
            <p className="muted">
              No reference answer yet. References are written and frozen before comparison runs (AH-02) and are
              always shown apart from generated answers.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
