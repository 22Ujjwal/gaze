import {
  safeHref,
  count,
  statusLabel,
  scoreLabel,
  clock,
} from "../cases/model.mjs";

export const ARM_ORDER = [
  "direct_argon",
  "tracer_argon",
  "tracer_recursive",
  "paper_context",
];

const validCount = (value) =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

/** Answering + index + clip/frame preparation, or null if any part is unknown. */
export function methodTokens(row) {
  const parts = [
    row.usage?.answer_tokens,
    row.usage?.index_tokens,
    row.usage?.recursive_preparation_tokens,
  ];
  return parts.every(validCount) ? parts.reduce((sum, value) => sum + value, 0) : null;
}

const scored = (row) =>
  ["completed", "complete"].includes(row.status) &&
  Number.isInteger(row.score?.correct) &&
  Number.isInteger(row.score?.total) &&
  row.score.total > 0;

/** One-line verdict for paired arms; null when there is nothing scored to say. */
export function summarizeComparison(comparison) {
  const arms = (comparison?.rows || []).filter(
    (row) => row.id !== "paper_context" && row.status !== "not_run",
  );
  if (!arms.length || !arms.every(scored)) return null;
  const scores = new Set(arms.map((row) => `${row.score.correct}/${row.score.total}`));
  const words = ["", "One", "Both", "All three", "All four"];
  const verdict =
    scores.size === 1
      ? `${words[arms.length] || `All ${arms.length}`} approaches scored ${[...scores][0]}.`
      : arms.map((row) => `${row.label}: ${row.score.correct}/${row.score.total}`).join(" · ") + ".";
  const tokens = arms
    .map((row) => ({ row, tokens: methodTokens(row) }))
    .filter((item) => item.tokens > 0)
    .sort((a, b) => a.tokens - b.tokens);
  if (tokens.length < 2) return verdict;
  const ratio = Math.round(tokens.at(-1).tokens / tokens[0].tokens);
  return ratio >= 2
    ? `${verdict} ${tokens[0].row.label} used ${ratio}× fewer tokens than ${tokens.at(-1).row.label}.`
    : verdict;
}

export function renderComparison(
  document,
  comparison,
  renderAnswer = (el, text) => {
    el.textContent = text;
  },
) {
  if (
    !Array.isArray(comparison?.rows) ||
    comparison.rows.length !== 4 ||
    new Set(comparison.rows.map((row) => row.id)).size !== 4 ||
    ARM_ORDER.some((id) => !comparison.rows.some((row) => row.id === id))
  )
    throw new Error("Expected the four explicitly reported comparison rows");
  const $ = (id) => document.getElementById(id);
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const link = (parent, label, value) => {
    const href = safeHref(value);
    if (!href) return;
    const a = node("a", label);
    a.href = href;
    if (href.startsWith("https://")) {
      a.target = "_blank";
      a.rel = "noopener noreferrer";
    }
    parent.append(a);
  };
  const traceDetails = (question) => {
    const trace = node("details", null, "trace-details");
    trace.append(
      node(
        "summary",
        question.usage
          ? `Steps · ${count(question.usage.total_tokens)} tokens`
          : "Steps",
      ),
    );
    const traceBody = node("div");
    if (question.trace?.length) {
      const steps = node("ol", null, "tool-steps");
      for (const step of question.trace) {
        const li = node("li");
        if (Object.hasOwn(step, "input") || Object.hasOwn(step, "output")) {
          const entry = node("details", null, "tool-step");
          entry.append(node("summary", step.type || "Recorded tool"));
          const values = node("div");
          for (const [label, key] of [
            ["Input", "input"],
            ["Output", "output"],
          ]) {
            values.append(node("h5", label));
            if (!Object.hasOwn(step, key))
              values.append(node("p", `No ${key} was recorded.`, "study-caption"));
            else if (key === "output" && typeof step[key] === "string") {
              const output = node("article", null, "tool-output");
              renderAnswer(output, step[key]);
              values.append(output);
            } else
              values.append(node("pre", JSON.stringify(step[key], null, 2), `tool-${key}`));
          }
          entry.append(values);
          li.append(entry);
        } else
          li.append(
            node("strong", step.type || "Recorded step"),
            node("p", step.summary || ""),
          );
        steps.append(li);
      }
      traceBody.append(steps);
    } else traceBody.append(node("p", "No inline trace was saved."));
    if (question.usage)
      traceBody.append(node("pre", JSON.stringify(question.usage, null, 2)));
    link(traceBody, "Open saved trace ↗", question.trace_href);
    trace.append(traceBody);
    return trace;
  };
  const rows = ARM_ORDER.map((id) =>
    comparison.rows.find((row) => row.id === id),
  );
  const arms = rows.filter((row) => row.id !== "paper_context");
  // State a summary or caveat once when every paired arm repeats it.
  const shared = (key) =>
    arms.every((row) => row[key] && row[key] === arms[0][key]) ? arms[0][key] : null;
  const sharedSummary = shared("result_summary");
  const sharedCaveat = shared("caveat");
  $("comparison-title").textContent = comparison.title || "Saved comparison";
  $("comparison-scope").textContent =
    `${comparison.source_label || "Source not reported"} · ${comparison.paired ? "Paired run" : "Not a paired quality comparison"}`;
  $("comparison-reference").textContent = [
    comparison.question_count == null
      ? "Question count not reported"
      : `${count(comparison.question_count)} question${comparison.question_count === 1 ? "" : "s"}`,
    comparison.reference_status || "Reference status not reported",
    sharedCaveat,
  ]
    .filter(Boolean)
    .join(" · ");
  const verdict = $("verdict");
  if (verdict) {
    const text = summarizeComparison(comparison);
    verdict.textContent = text || "";
    verdict.hidden = !text;
  }
  const maxTokens = Math.max(0, ...arms.map((row) => methodTokens(row) ?? 0));
  const questions = $("question-results");
  questions.replaceChildren();
  const byQuestion = new Map();
  $("comparison-rows").replaceChildren(
    ...rows.map((row) => {
      const tr = node("tr");
      tr.dataset.arm = row.id;
      if (row.id === "paper_context") tr.className = "paper-row";
      const name = node("th");
      name.scope = "row";
      name.append(
        node("strong", row.label || row.id),
        node(
          "span",
          statusLabel(
            row.id === "paper_context" ? "paper_context" : row.status,
          ),
          "row-note",
        ),
      );
      const result = node("td");
      result.append(node("strong", scoreLabel(row)));
      const isArm = row.id !== "paper_context";
      if (!(isArm && sharedSummary))
        result.append(node("p", row.result_summary || "No saved result."));
      if (row.caveat && !(isArm && sharedCaveat))
        result.append(node("p", row.caveat, "row-note"));
      const usage = node("td", null, "usage-cell");
      if (row.id === "paper_context" || row.status === "not_run")
        usage.append(
          node(
            "span",
            row.id === "paper_context" ? "Not comparable here" : "No run",
          ),
        );
      else {
        const tokens = methodTokens(row);
        const primary = node("div", null, "method-usage");
        primary.append(
          node("span", "Answering + method preparation"),
          node("strong", tokens == null ? "Not reported" : `${count(tokens)} tokens`),
        );
        if (tokens != null && maxTokens > 0) {
          const bar = node("span", null, "token-bar");
          bar.setAttribute("aria-hidden", "true");
          const fill = node("i");
          fill.style.width = `${Math.max(2, (tokens / maxTokens) * 100)}%`;
          bar.append(fill);
          primary.append(bar);
        }
        const fullAccounting = node("details", null, "usage-details");
        fullAccounting.append(node("summary", "Full accounting"));
        usage.append(primary, fullAccounting);
        const components = [
          ["Answering", "answer_tokens"],
          ["TRACER index", "index_tokens"],
        ];
        if (
          row.id === "tracer_recursive" ||
          row.usage?.recursive_preparation_tokens != null
        )
          components.push([
            "Clip / frame / crop preparation",
            "recursive_preparation_tokens",
          ]);
        if (
          row.id === "tracer_recursive" ||
          row.usage?.first_pass_selection_tokens != null
        )
          components.push([
            "First-pass selection context",
            "first_pass_selection_tokens",
          ]);
        if ("prior_attempt_tokens" in (row.usage || {}))
          components.push(["Prior discovery attempts", "prior_attempt_tokens"]);
        if (
          row.usage?.accounting_complete === false &&
          row.usage?.reported_component_tokens != null
        )
          components.push(["Reported subtotal", "reported_component_tokens"]);
        components.push(["Total", "total_tokens"]);
        for (const [label, key] of components) {
          const line = node("p");
          line.append(
            node("span", label),
            node("strong", count(row.usage?.[key])),
          );
          fullAccounting.append(line);
        }
        if (row.usage?.accounting_complete === false)
          fullAccounting.append(
            node(
              "small",
              "Accounting incomplete; reported components are not a complete total.",
            ),
          );
        if (row.usage?.historical_attempts_complete === false)
          fullAccounting.append(
            node(
              "small",
              row.usage.prior_attempt_unknown_count == null
                ? "Prior discovery usage was not fully recorded."
                : `${row.usage.prior_attempt_unknown_count} prior discovery attempt(s) have unknown usage.`,
            ),
          );
        if (Number.isFinite(row.usage?.elapsed_seconds))
          fullAccounting.append(
            node(
              "small",
              `${row.usage.elapsed_seconds.toLocaleString("en-US", { maximumFractionDigits: 2 })} s · answering wall time`,
            ),
          );
      }
      const evidence = node("td", null, "evidence-links");
      link(evidence, "Saved record ↗", row.evidence_href);
      if (row.id !== "paper_context" && row.questions?.length) {
        const anchor = `answers-${row.id}`;
        link(
          evidence,
          `${row.questions.length} saved answer${row.questions.length === 1 ? "" : "s"} ↓`,
          `#${anchor}`,
        );
        row.questions.forEach((question, index) => {
          const key = question.id ?? `index-${index}`;
          if (!byQuestion.has(key)) byQuestion.set(key, []);
          byQuestion.get(key).push({ row, question, anchor: index === 0 ? anchor : null });
        });
      }
      if (!evidence.childElementCount) evidence.textContent = "Not available";
      tr.append(name, result, usage, evidence);
      return tr;
    }),
  );
  let number = 0;
  for (const entries of byQuestion.values()) {
    number += 1;
    const first = entries[0].question;
    const group = node("section", null, "question-group");
    group.append(node("h3", `Q${number}. ${first.question || `Question ${first.id}`}`));
    const withOptions = entries.find(
      ({ question }) =>
        question.options &&
        typeof question.options === "object" &&
        !Array.isArray(question.options),
    );
    if (withOptions) {
      const options = node("ol", null, "question-options");
      for (const [letter, text] of Object.entries(withOptions.question.options)) {
        const option = node("li");
        option.append(node("strong", `${letter}. `), document.createTextNode(String(text)));
        options.append(option);
      }
      group.append(options);
    }
    const withReference = entries.find(({ question }) => question.reference != null);
    if (withReference) {
      const p = node("p", null, "reference-answer");
      p.append(
        node("strong", "Reference: "),
        document.createTextNode(String(withReference.question.reference)),
      );
      group.append(p);
    }
    const grid = node("div", null, "arm-answers");
    for (const { row, question, anchor } of entries) {
      const details = node("details", null, "question-result");
      if (anchor) details.id = anchor;
      const summary = node("summary");
      summary.append(node("span", row.label || row.id));
      summary.append(
        node(
          "span",
          typeof question.correct === "boolean"
            ? question.correct
              ? "Correct"
              : "Incorrect"
            : "Not scored",
          `answer-verdict${question.correct === false ? " is-wrong" : question.correct ? " is-right" : ""}`,
        ),
      );
      details.append(summary);
      const body = node("div", null, "question-body");
      const answer = node("article", null, "answer-text");
      renderAnswer(answer, question.answer || "No saved answer.");
      body.append(answer);
      if (question.citations?.length) {
        const citations = node("ul", null, "citation-list");
        for (const citation of question.citations) {
          const li = node("li");
          const label =
            citation.label ||
            `${clock(citation.start_seconds)}${Number.isFinite(citation.end_seconds) ? `–${clock(citation.end_seconds)}` : ""}`;
          if (safeHref(citation.url)) link(li, label, citation.url);
          else li.textContent = label;
          citations.append(li);
        }
        body.append(node("h4", "Cited moments"), citations);
      }
      body.append(traceDetails(question));
      details.append(body);
      grid.append(details);
    }
    group.append(grid);
    questions.append(group);
  }
  if (!questions.childElementCount)
    questions.append(
      node(
        "p",
        "No per-question answers are available for this selection.",
        "loading-note",
      ),
    );
}

if (
  typeof document !== "undefined" &&
  document.getElementById("comparison-picker")
) {
  async function init() {
    const response = await fetch("./results.json");
    if (!response.ok) throw new Error("Results unavailable");
    const data = await response.json();
    if (
      data.schema_version !== 1 ||
      !Array.isArray(data.comparisons) ||
      !data.comparisons.length
    )
      throw new Error("Unsupported results envelope");
    const { renderAnalysis } = await import("../assets/state.mjs");
    const picker = document.getElementById("comparison-picker");
    document.querySelector(".results-toolbar").hidden = data.comparisons.length < 2;
    for (const item of data.comparisons) {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.title;
      picker.append(option);
    }
    const query = new URLSearchParams(location.search).get("run");
    if (data.comparisons.some((item) => item.id === query))
      picker.value = query;
    const show = () => {
      const item = data.comparisons.find(
        (candidate) => candidate.id === picker.value,
      );
      renderComparison(document, item, renderAnalysis);
      document.getElementById("results-workspace").hidden = false;
      const url = new URL(location.href);
      url.searchParams.set("run", item.id);
      history.replaceState(null, "", url);
    };
    picker.addEventListener("change", show);
    show();
  }
  init().catch(() => {
    document.getElementById("results-error").hidden = false;
    document.getElementById("results-workspace").hidden = true;
  });
}
