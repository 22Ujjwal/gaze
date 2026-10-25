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
  "paper_context",
  "tracer_recursive",
];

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
  $("comparison-title").textContent = comparison.title || "Saved comparison";
  $("comparison-scope").textContent =
    `${comparison.source_label || "Source not reported"} · ${comparison.paired ? "Paired run" : "Not a paired quality comparison"}`;
  $("comparison-reference").textContent =
    `${comparison.question_count == null ? "Question count not reported" : `${count(comparison.question_count)} question${comparison.question_count === 1 ? "" : "s"}`} · ${comparison.reference_status || "Reference status not reported"}`;
  const questions = $("question-results");
  questions.replaceChildren();
  const rows = ARM_ORDER.map((id) =>
    comparison.rows.find((row) => row.id === id),
  );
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
      const resultDetails = node("details", null, "row-details");
      resultDetails.append(
        node("summary", "Details"),
        node("p", row.result_summary || "No saved result."),
      );
      if (row.caveat) resultDetails.append(node("p", row.caveat, "row-note"));
      result.append(resultDetails);
      const usage = node("td", null, "usage-cell");
      if (row.id === "paper_context" || row.status === "not_run")
        usage.append(
          node(
            "span",
            row.id === "paper_context" ? "Not comparable here" : "No run",
          ),
        );
      else {
        const methodComponents = [
          row.usage?.answer_tokens,
          row.usage?.index_tokens,
          row.usage?.recursive_preparation_tokens,
        ];
        const methodTokens = methodComponents.every(
          (value) =>
            typeof value === "number" && Number.isFinite(value) && value >= 0,
        )
          ? methodComponents.reduce((sum, value) => sum + value, 0)
          : null;
        const primary = node("div", null, "method-usage");
        primary.append(
          node("span", "Answering + method preparation"),
          node(
            "strong",
            methodTokens == null
              ? "Not reported"
              : `${count(methodTokens)} tokens`,
          ),
        );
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
        const group = node("section", null, "answer-group");
        group.id = anchor;
        group.append(node("h3", row.label || row.id));
        for (const question of row.questions) {
          const details = node("details", null, "question-result");
          const summary = node("summary");
          summary.append(
            node("span", question.question || `Question ${question.id}`),
          );
          if (typeof question.correct === "boolean")
            summary.append(
              node(
                "span",
                question.correct ? "Correct" : "Incorrect",
                "answer-verdict",
              ),
            );
          else summary.append(node("span", "Not scored", "answer-verdict"));
          details.append(summary);
          const body = node("div", null, "question-body");
          if (
            question.options &&
            typeof question.options === "object" &&
            !Array.isArray(question.options)
          ) {
            const options = node("ol", null, "question-options");
            for (const [letter, text] of Object.entries(question.options)) {
              const option = node("li");
              option.append(
                node("strong", `${letter}. `),
                document.createTextNode(String(text)),
              );
              options.append(option);
            }
            body.append(node("h4", "Frozen answer options"), options);
          }
          const answer = node("article", null, "answer-text");
          renderAnswer(answer, question.answer || "No saved answer.");
          body.append(answer);
          if (question.reference != null) {
            const p = node("p", null, "reference-answer");
            p.append(
              node("strong", "Reference: "),
              document.createTextNode(String(question.reference)),
            );
            body.append(p);
          }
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
            body.append(node("h4", "Returned source citations"), citations);
          }
          if (question.usage) {
            const p = node(
              "p",
              `Question total: ${count(question.usage.total_tokens)} tokens`,
              "study-caption",
            );
            body.append(p);
          }
          const trace = node("details", null, "trace-details");
          trace.append(node("summary", "Recorded steps and usage"));
          const traceBody = node("div");
          if (question.trace?.length) {
            const steps = node("ol", null, "tool-steps");
            for (const step of question.trace) {
              const li = node("li");
              if (
                Object.hasOwn(step, "input") ||
                Object.hasOwn(step, "output")
              ) {
                const entry = node("details", null, "tool-step");
                entry.append(node("summary", step.type || "Recorded tool"));
                const values = node("div");
                for (const [label, key] of [
                  ["Input", "input"],
                  ["Output", "output"],
                ]) {
                  values.append(node("h5", label));
                  if (!Object.hasOwn(step, key))
                    values.append(
                      node("p", `No ${key} was recorded.`, "study-caption"),
                    );
                  else if (key === "output" && typeof step[key] === "string") {
                    const output = node("article", null, "tool-output");
                    renderAnswer(output, step[key]);
                    values.append(output);
                  } else
                    values.append(
                      node(
                        "pre",
                        JSON.stringify(step[key], null, 2),
                        `tool-${key}`,
                      ),
                    );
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
          } else
            traceBody.append(
              node("p", "No inline trace was supplied for this saved result."),
            );
          if (question.usage)
            traceBody.append(
              node("pre", JSON.stringify(question.usage, null, 2)),
            );
          link(traceBody, "Open saved trace ↗", question.trace_href);
          trace.append(traceBody);
          body.append(trace);
          details.append(body);
          group.append(details);
        }
        questions.append(group);
      }
      if (!evidence.childElementCount) evidence.textContent = "Not available";
      tr.append(name, result, usage, evidence);
      return tr;
    }),
  );
  if (!questions.childElementCount)
    questions.append(
      node(
        "p",
        "No per-question answers are available for this selection.",
        "loading-note",
      ),
    );
}

export function renderEvidenceReview(container, review) {
  if (
    review?.schema_version !== 1 ||
    review.kind !== "exploratory_evidence_review" ||
    review.scores_changed !== false ||
    !Array.isArray(review.findings)
  )
    throw new Error("Unsupported evidence review");
  const document = container.ownerDocument;
  const node = (tag, text) => {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  };
  container.replaceChildren();
  for (const finding of review.findings) {
    const item = node("article", "");
    item.append(
      node("h4", finding.title),
      node("p", "Needs review · scores unchanged"),
      node("blockquote", finding.quote),
      node("p", finding.assessment),
    );
    for (const [label, key] of [
      ["Inspect source", "source_href"],
      ["Saved tool record", "record_href"],
    ]) {
      const href = safeHref(finding[key]);
      if (!href) continue;
      const link = node("a", label);
      link.href = href;
      item.append(link);
    }
    item.append(node("p", finding.effect_on_score));
    container.append(item);
  }
  container.append(node("p", review.scope));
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
    for (const item of data.comparisons) {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.title;
      picker.append(option);
    }
    const query = new URLSearchParams(location.search).get("run");
    if (data.comparisons.some((item) => item.id === query))
      picker.value = query;
    let reviewRevision = 0;
    const show = () => {
      const item = data.comparisons.find(
        (candidate) => candidate.id === picker.value,
      );
      renderComparison(document, item, renderAnalysis);
      const revision = ++reviewRevision;
      const review = document.getElementById("evidence-review");
      review.hidden = true;
      const reviewHref = safeHref(item.quality_review_href);
      if (reviewHref && reviewHref.startsWith("/"))
        fetch(reviewHref)
          .then((response) => {
            if (!response.ok) throw new Error("Review unavailable");
            return response.json();
          })
          .then((data) => {
            if (revision !== reviewRevision) return;
            renderEvidenceReview(
              document.getElementById("evidence-review-body"),
              data,
            );
            review.hidden = false;
          })
          .catch(() => {});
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
