import { createTracerTimeline } from "../tracer/timeline.mjs";
import { binAt, elapsed } from "../tracer/source-time.mjs";

/** Text equivalent of the selected heatmap bin; uses the same interval lookup. */
export function renderSelectedActivity(document, data, seconds) {
  const bin = data.bins[binAt(data.bins, seconds)];
  document.getElementById("selected-activity-range").textContent =
    `${elapsed(bin.start_seconds)}–${elapsed(bin.end_seconds)}`;
  document.getElementById("selected-activity-values").replaceChildren(
    ...data.activity_labels.map((label, index) => {
      const row = document.createElement("tr");
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = label.replaceAll("_", " ");
      const value = document.createElement("td");
      value.textContent =
        bin.bits[index] === 1
          ? "Predicted active (1)"
          : "Not labeled active (0)";
      row.append(name, value);
      return row;
    }),
  );
}

/** Exact interval mapping; the second montage cut jumps over omitted footage. */
export function originalSeconds(segments, seconds) {
  if (!Number.isFinite(seconds) || !Array.isArray(segments) || !segments.length)
    return null;
  const segment =
    segments.find(
      (item) => seconds >= item.start_seconds && seconds < item.end_seconds,
    ) || (seconds === segments.at(-1).end_seconds ? segments.at(-1) : null);
  return segment
    ? segment.source_start_seconds + seconds - segment.start_seconds
    : null;
}

export function validateTimeline(data) {
  if (
    data?.kind !== "saved_benchmark_tracer_index" ||
    data.schema_version !== 1 ||
    !/^[A-Za-z0-9_-]{11}$/.test(data.source?.youtube_id || "") ||
    !Array.isArray(data.bins) ||
    !data.bins.length ||
    data.activity_labels?.length !== 15 ||
    !Number.isFinite(data.source.duration_seconds) ||
    data.source.duration_seconds <= 0
  )
    throw new Error("Unsupported timeline");
  let end = 0;
  for (const bin of data.bins) {
    if (
      bin.start_seconds !== end ||
      !(bin.end_seconds > end) ||
      bin.bits?.length !== 15 ||
      !bin.bits.every((value) => value === 0 || value === 1) ||
      typeof bin.caption !== "string"
    )
      throw new Error("Incomplete timeline");
    end = bin.end_seconds;
  }
  if (
    end !== data.source.duration_seconds ||
    !Array.isArray(data.composition?.segments) ||
    !data.composition.segments.length
  )
    throw new Error("Incomplete source mapping");
  end = 0;
  for (const segment of data.composition.segments) {
    if (
      segment.start_seconds !== end ||
      !(segment.end_seconds > end) ||
      !Number.isFinite(segment.source_start_seconds) ||
      !Number.isFinite(segment.source_end_seconds) ||
      segment.source_start_seconds < 0 ||
      Math.abs(
        segment.end_seconds -
          segment.start_seconds -
          (segment.source_end_seconds - segment.source_start_seconds),
      ) > 0.001
    )
      throw new Error("Invalid source mapping");
    end = segment.end_seconds;
  }
  if (end !== data.source.duration_seconds)
    throw new Error("Truncated source mapping");
  return data;
}

if (
  typeof document !== "undefined" &&
  document.getElementById("benchmark-timeline")
) {
  const section = document.getElementById("benchmark-timeline");
  const picker = document.getElementById("comparison-picker");
  let data, renderer, renderAnalysis;
  const $ = (id) => document.getElementById(id);
  function seek(seconds, play = false) {
    const original = originalSeconds(data.composition.segments, seconds);
    if (original == null) return;
    renderer.setPosition(seconds);
    renderSelectedActivity(document, data, seconds);
    $("benchmark-source-position").textContent =
      `Montage ${elapsed(seconds)} → original recording ${elapsed(original)}`;
    $("benchmark-source-link").href =
      `https://www.youtube.com/watch?v=${data.source.youtube_id}&t=${Math.floor(original)}s`;
    if (play)
      $("benchmark-source-player").src =
        `https://www.youtube-nocookie.com/embed/${data.source.youtube_id}?start=${Math.floor(original)}&autoplay=1`;
  }
  function sync() {
    const visible = data && picker.value === data.comparison_id;
    section.hidden = !visible;
    if (!visible) {
      $("benchmark-source-player").removeAttribute("src");
      return;
    }
    if (!renderer) {
      renderer = createTracerTimeline({
        data,
        onSeek: (seconds) => seek(seconds, true),
      });
      renderAnalysis($("benchmark-report"), data.report.markdown, {
        durationSeconds: data.source.duration_seconds,
        onTimestamp: (seconds) => seek(seconds, true),
      });
      const list = $("benchmark-source-segments");
      for (const segment of data.composition.segments) {
        const li = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = `Montage ${elapsed(segment.start_seconds)}–${elapsed(segment.end_seconds)} → original ${elapsed(segment.source_start_seconds)}–${elapsed(segment.source_end_seconds)}`;
        button.addEventListener("click", () =>
          seek(segment.start_seconds, true),
        );
        li.append(button);
        list.append(li);
      }
    }
    seek(0);
    $("benchmark-source-player").src =
      `https://www.youtube-nocookie.com/embed/${data.source.youtube_id}?start=${Math.floor(originalSeconds(data.composition.segments, 0))}`;
    // Repaint after a hidden comparison becomes visible and has a real width.
    requestAnimationFrame(() => renderer.setPosition(0));
  }
  section.addEventListener("toggle", () => {
    if (section.open && renderer)
      renderer.setPosition(Number($("sourceSeek").value) || 0);
  });
  picker.addEventListener("change", sync);
  new MutationObserver(sync).observe(picker, { childList: true });
  Promise.all([
    fetch("./jockey/timeline.json").then((response) => {
      if (!response.ok) throw new Error("Saved timeline unavailable");
      return response.json();
    }),
    import("../assets/state.mjs"),
  ])
    .then(([value, rendering]) => {
      renderAnalysis = rendering.renderAnalysis;
      data = validateTimeline(value);
      sync();
    })
    .catch(() => {
      section.hidden = false;
      $("benchmark-timeline-content").hidden = true;
      $("benchmark-timeline-error").hidden = false;
    });
}
