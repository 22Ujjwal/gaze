import { safeHref, previewUrl, statusLabel, clock } from "./model.mjs";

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
        const iframe = node("iframe");
        iframe.src = embed;
        iframe.title = `${item.title} — official source`;
        iframe.loading = "lazy";
        iframe.allow =
          "accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture; fullscreen";
        iframe.referrerPolicy = "strict-origin-when-cross-origin";
        iframe.allowFullscreen = true;
        preview.append(iframe);
      } else {
        preview.classList.add("publisher-preview");
        preview.append(
          node("span", "PUBLISHER SOURCE", "eyebrow"),
          node("strong", item.title),
          node("span", "Open the original recording at its publisher."),
        );
      }
      const body = node("div", null, "source-card-body");
      const topline = node("div", null, "source-card-topline");
      topline.append(
        node("span", item.kind?.replaceAll("_", " ") || "Recording", "eyebrow"),
        node("span", statusLabel(item.status), "availability"),
      );
      body.append(
        topline,
        node("h2", item.title),
        node("p", item.summary || "No analysis summary is available."),
      );
      if (Number.isFinite(item.source?.duration_seconds))
        body.append(
          node(
            "p",
            `${clock(item.source.duration_seconds)} · source duration`,
            "source-duration",
          ),
        );
      const links = node("div", null, "source-actions");
      for (const [href, label, primary] of [
        [item.timeline_href, "Open case timeline →", true],
        [item.inspection_href, "Deep inspection →", false],
        [item.source?.url, "Original recording ↗", false],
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
}
