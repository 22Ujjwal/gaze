import { safeHref, previewUrl, statusLabel, humanDuration } from "./model.mjs";
import { summarizeComparison } from "../benchmark/app.js";

export function renderSources(container, catalog) {
  if (
    catalog?.schema_version !== 1 ||
    !Array.isArray(catalog.cases) ||
    catalog.cases.length === 0
  )
    throw new Error("Unsupported source catalog");
  const document = container.ownerDocument;
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  container.replaceChildren(
    ...catalog.cases.map((item) => {
      const article = node("article", null, "source-card");
      const preview = node("div", null, "source-preview");
      const embed = previewUrl(item.source);
      if (embed) {
        // Show a still until the reader asks to play; the player loads on click.
        const play = node("button", null, "play-facade");
        play.type = "button";
        play.dataset.src = embed;
        play.setAttribute("aria-label", `Play ${item.title}`);
        if (/^[A-Za-z0-9_-]{11}$/.test(item.source?.youtube_id || "")) {
          const img = node("img");
          img.src = `https://i.ytimg.com/vi/${item.source.youtube_id}/hqdefault.jpg`;
          img.alt = "";
          img.loading = "lazy";
          play.append(img);
        }
        play.append(node("span", null, "play-icon"));
        play.addEventListener("click", () => {
          const iframe = node("iframe");
          iframe.src = `${embed}${embed.includes("?") ? "&" : "?"}autoplay=1`;
          iframe.title = `${item.title} — official source`;
          iframe.allow =
            "accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture; fullscreen";
          iframe.referrerPolicy = "strict-origin-when-cross-origin";
          iframe.allowFullscreen = true;
          preview.replaceChildren(iframe);
        });
        preview.append(play);
      } else {
        preview.classList.add("publisher-preview");
        preview.append(
          node("strong", item.title),
          node("span", "Plays at the publisher."),
        );
      }
      const body = node("div", null, "source-card-body");
      const topline = node("div", null, "source-card-topline");
      topline.append(
        node("span", item.kind?.replaceAll("_", " ") || "Recording", "eyebrow"),
      );
      if (!["completed", "complete"].includes(item.status))
        topline.append(node("span", statusLabel(item.status), "availability"));
      body.append(
        topline,
        node("h2", item.title),
        node("p", item.summary || "No analysis summary is available."),
      );
      const duration = humanDuration(item.source?.duration_seconds);
      if (duration) body.append(node("p", duration, "source-duration"));
      const links = node("div", null, "source-actions");
      for (const [href, label, primary] of [
        [item.timeline_href, "Open case timeline", true],
        [item.inspection_href, "Deep inspection →", false],
      ]) {
        const safe = safeHref(href);
        if (!safe) continue;
        const a = node("a", label, primary ? "primary-action" : "text-action");
        a.href = safe;
        if (safe.startsWith("https://")) {
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        }
        links.append(a);
      }
      body.append(links);
      article.append(preview, body);
      return article;
    }),
  );
}

if (
  typeof document !== "undefined" &&
  document.getElementById("source-cards")
) {
  fetch("/cases/catalog.json")
    .then((response) => {
      if (!response.ok) throw new Error("Catalog unavailable");
      return response.json();
    })
    .then((data) =>
      renderSources(document.getElementById("source-cards"), data),
    )
    .catch(() => {
      document.getElementById("source-cards").replaceChildren();
      document.getElementById("catalog-error").hidden = false;
    });
  const headline = document.getElementById("headline-result");
  if (headline)
    fetch("/benchmark/results.json")
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        const comparison = data?.comparisons?.[0];
        const text = comparison && summarizeComparison(comparison);
        if (!text) return;
        const a = document.createElement("a");
        a.href = `/benchmark/?run=${encodeURIComponent(comparison.id)}`;
        a.textContent = `${text} →`;
        headline.replaceChildren(a);
        headline.hidden = false;
      })
      .catch(() => {});
}
