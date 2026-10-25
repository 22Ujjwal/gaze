/** Display checks shared by saved-source and result pages. */
export { clock, validTime } from "../documentary/model.mjs";

export function safeHref(value) {
  if (typeof value !== "string" || /[\s\\\u0000-\u001f]/.test(value))
    return null;
  if (/^#[A-Za-z0-9_.:-]+$/.test(value)) return value;
  if (value.startsWith("/") && !value.startsWith("//")) return value;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

export function previewUrl(source) {
  if (/^[A-Za-z0-9_-]{11}$/.test(source?.youtube_id || ""))
    return `https://www.youtube-nocookie.com/embed/${source.youtube_id}`;
  const href = safeHref(source?.embed_url);
  if (!href || !href.startsWith("https://")) return null;
  const url = new URL(href);
  if (url.hostname === "fast.wistia.net")
    return /^\/embed\/iframe\/[A-Za-z0-9]+$/.test(url.pathname) ? href : null;
  return [
    "jomi.com",
    "www.jomi.com",
    "player.vimeo.com",
    "www.youtube-nocookie.com",
  ].includes(url.hostname)
    ? href
    : null;
}

export function count(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value.toLocaleString("en-US")
    : "Not reported";
}

export function statusLabel(value) {
  const labels = {
    completed: "Completed",
    complete: "Completed",
    ready: "Evidence available",
    source_only: "Source available · analysis not run",
    not_run: "Not run",
    pending: "Pending",
    running: "Running",
    failed: "Failed",
    incomplete: "Incomplete",
    paper_context: "Different dataset · paper context",
    completed_without_crop: "Completed · no crop proposed",
    completed_without_keyframe: "Completed · no frame proposed",
  };
  return (
    labels[value] ||
    (typeof value === "string"
      ? value.replaceAll("_", " ")
      : "Status not reported")
  );
}

export function scoreLabel(row) {
  if (row.id === "paper_context") return "Different dataset";
  if (
    ["not_run", "pending", "running", "failed", "incomplete"].includes(
      row.status,
    )
  )
    return statusLabel(row.status);
  const score = row.score;
  if (
    score &&
    Number.isInteger(score.correct) &&
    Number.isInteger(score.total) &&
    score.total > 0 &&
    score.correct >= 0 &&
    score.correct <= score.total
  )
    return `${score.correct} / ${score.total} correct`;
  return "Not scored";
}

export function humanDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return `${Math.round(seconds)} s`;
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${minutes % 60} min` : `${minutes} min`;
}
