import { createDocumentaryTimeline } from "../documentary/events.mjs";
import { CATEGORIES } from "../documentary/model.mjs";
import {
  safeHref,
  previewUrl,
  clock,
  validTime,
  count,
  statusLabel,
} from "./model.mjs";

export function renderInspection(container, data, { onSeek = () => {} } = {}) {
  if (
    data?.schema_version !== 1 ||
    data.kind !== "case_video_inspection" ||
    !Array.isArray(data.clips)
  )
    throw new Error("Unsupported inspection envelope");
  const document = container.ownerDocument;
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const paragraph = (parent, label, value) => {
    if (value == null || value === "") return;
    const p = node("p");
    if (label) p.append(node("strong", `${label}: `));
    p.append(document.createTextNode(String(value)));
    parent.append(p);
  };
  const list = (parent, label, items) => {
    if (!Array.isArray(items) || !items.length) return;
    const block = node("div", null, "inspection-list");
    block.append(node("h4", label));
    const ul = node("ul");
    items.forEach((item) => ul.append(node("li", String(item))));
    block.append(ul);
    parent.append(block);
  };
  const seek = (seconds, label = clock(seconds)) => {
    const button = node("button", label, "timestamp");
    button.type = "button";
    button.disabled = !Number.isFinite(seconds) || seconds < 0;
    button.addEventListener("click", () => onSeek(seconds));
    return button;
  };
  const details = (parent, label, value) => {
    const element = node("details", null, "trace-details");
    element.append(
      node("summary", label),
      node("pre", JSON.stringify(value, null, 2)),
    );
    parent.append(element);
  };
  const image = (parent, href, alt) => {
    const safe = safeHref(href);
    if (!safe) {
      parent.append(
        node(
          "p",
          "Image is not published here. Use the source timestamp to inspect the recording.",
          "unpublished-image",
        ),
      );
      return;
    }
    const link = node("a");
    link.href = safe;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const img = node("img");
    img.src = safe;
    img.alt = alt;
    img.loading = "lazy";
    link.append(img);
    parent.append(link);
  };

  container.replaceChildren();
  const run = data.run || {};
  const summary = node("div", null, "inspection-summary");
  summary.append(
    node("strong", statusLabel(data.status)),
    node(
      "span",
      `${count(run.generation_slots_started ?? run.generation_calls)} stage attempts · ${count(run.reported_tokens)} reported tokens`,
    ),
  );
  container.append(summary);
  paragraph(
    container,
    null,
    "This saved second pass is unscored. It does not establish clinical correctness or a matched TRACER comparison.",
  );
  if (run.usage_complete === false)
    paragraph(
      container,
      "Accounting incomplete",
      "Some usage was not reported; the displayed tokens are not a complete total.",
    );
  if (data.recovery)
    paragraph(
      container,
      "Recovered saved output",
      `The original run was ${data.recovery.original_status || "not complete"}. Saved responses were replayed with a documented format correction; ${count(data.recovery.new_generation_requests)} new stage request(s). The original failure is preserved in provenance.`,
    );
  for (const [clipIndex, clip] of data.clips.entries()) {
    const section = node("details", null, "inspection-clip");
    section.open = clipIndex === 0;
    const heading = node("summary", null, "inspection-clip-heading");
    heading.append(
      node(
        "h3",
        `${clip.id} · ${clock(clip.source_interval?.start_seconds)}–${clock(clip.source_interval?.end_seconds)}`,
      ),
      node("span", statusLabel(clip.status), "availability"),
    );
    section.append(heading);
    if (clip.source_excerpt?.derivative)
      paragraph(section, "Source excerpt", clip.source_excerpt.derivative);
    const observations = node("div", null, "inspection-observations");
    for (const event of clip.observations || []) {
      const card = node("article", null, "inspection-observation");
      card.append(
        seek(
          event.source_start_seconds,
          `${clock(event.source_start_seconds)}–${clock(event.source_end_seconds)}`,
        ),
      );
      paragraph(card, "View", event.view);
      list(card, "Visible actions", event.visible_actions);
      list(card, "Spoken or narrated", event.audible_or_narrated);
      list(card, "On-screen text", event.on_screen_text);
      if (event.visible_staff_count != null)
        paragraph(
          card,
          "Model-reported visible staff",
          `${event.visible_staff_count}. ${event.staff_count_basis || "Basis not supplied."}`,
        );
      paragraph(card, "Uncertainty", event.uncertainty);
      observations.append(card);
    }
    if (!observations.childElementCount)
      observations.append(
        node("p", "No validated clip observations were saved.", "loading-note"),
      );
    if (clip.frame_checks?.length)
      section.append(
        node("h4", "Check the selected source frames", "frames-heading"),
      );
    const frames = node("div", null, "inspection-frames");
    for (const frame of clip.frame_checks || []) {
      const card = node("article", null, "frame-check");
      const heading = node("h4");
      heading.append(
        document.createTextNode(`Frame ${frame.frame_index + 1} · `),
        seek(frame.decoded_source_seconds),
      );
      card.append(heading);
      image(
        card,
        frame.image_href,
        `Actual source frame at ${clock(frame.decoded_source_seconds)}`,
      );
      paragraph(card, "Video proposal", frame.video_proposal?.visible_reason);
      paragraph(
        card,
        "Frame-only observation",
        frame.image_observation?.visible_description,
      );
      if (typeof frame.image_observation?.manual_action_visible === "boolean")
        paragraph(
          card,
          "Frame model reports",
          frame.image_observation.manual_action_visible
            ? "A manual action is visible."
            : "No manual action is visible.",
        );
      paragraph(card, "Uncertainty", frame.image_observation?.uncertainty);
      paragraph(
        card,
        "Cross-check status",
        statusLabel(frame.verification_status),
      );
      details(card, "Requested time, decoded time and image hash", {
        requested_source_seconds: frame.requested_source_seconds,
        decoded_source_seconds: frame.decoded_source_seconds,
        decoded_clip_seconds: frame.decoded_clip_seconds,
        sha256: frame.sha256,
        width: frame.width,
        height: frame.height,
        region_proposed: frame.image_observation?.region ?? null,
      });
      frames.append(card);
    }
    section.append(frames);
    if (clip.crop_analysis) {
      const crop = clip.crop_analysis;
      const card = node("article", null, "crop-check");
      card.append(node("h4", "Pixel crop"), seek(crop.source_seconds));
      image(
        card,
        crop.image_href,
        `Actual pixel crop from source frame at ${clock(crop.source_seconds)}`,
      );
      paragraph(
        card,
        "Crop observation",
        crop.observation?.visible_description,
      );
      list(
        card,
        "Additional visible detail",
        crop.observation?.added_visible_detail,
      );
      list(card, "Not established", crop.observation?.not_established);
      paragraph(
        card,
        "Same-frame consistency",
        crop.observation?.same_frame_consistency,
      );
      details(card, "Crop coordinates and hash", {
        frame_index: crop.frame_index,
        box_2d: crop.box_2d,
        pixel_xyxy: crop.pixel_xyxy,
        sha256: crop.sha256,
      });
      section.append(card);
    } else
      paragraph(
        section,
        "Crop stage",
        statusLabel(clip.crop_status || "not_run"),
      );
    const observationDetails = node("details", null, "observation-details");
    observationDetails.append(
      node(
        "summary",
        `${clip.observations?.length || 0} timestamped video observations`,
      ),
      observations,
    );
    list(observationDetails, "Continuity limits", clip.continuity_limits);
    section.append(observationDetails);
    details(
      section,
      "Recorded model stages, prompts and API usage",
      clip.stages || [],
    );
    if (clip.error) details(section, "Saved error", clip.error);
    container.append(section);
  }
  details(container, "Run budget, prior first-pass usage and provenance", {
    source: data.source,
    plan: data.plan,
    run: data.run,
    recovery: data.recovery ?? null,
  });
}

if (
  typeof document !== "undefined" &&
  document.getElementById("case-workspace")
) {
  const $ = (id) => document.getElementById(id);
  let timeline,
    source,
    duration,
    player,
    playerReady = false;
  const read = async (href) => {
    const safe = safeHref(href);
    if (!safe || !safe.startsWith("/"))
      throw new Error("Only reviewed local data assets are supported");
    const response = await fetch(safe);
    if (!response.ok) throw new Error("Saved asset unavailable");
    return response.json();
  };
  function sourceUrl(seconds = 0) {
    if (!source.youtube_id) return safeHref(source.url);
    return `https://www.youtube.com/watch?v=${source.youtube_id}&t=${Math.floor(seconds)}s`;
  }
  function seek(seconds) {
    if (!validTime(seconds, null, duration)) return;
    timeline?.setPosition(seconds);
    $("source-link").href = sourceUrl(seconds);
    if (!$("source-video").hidden) $("source-video").currentTime = seconds;
    else if (playerReady && source.youtube_id) player.seekTo(seconds, true);
    else if (playerReady) player.time(seconds);
    else if (source.youtube_id) {
      const url = new URL(previewUrl(source));
      url.searchParams.set("start", Math.floor(seconds));
      $("sourcePlayer").src = url.href;
    } else
      $("playback-state").textContent =
        `Selected ${clock(seconds)} · use the publisher player to inspect this time`;
    $("case-workspace").scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "start",
    });
  }
  function selectEvent(event) {
    $("selectionLabel").textContent = "MODEL-REPORTED EVENT";
    $("selectionTitle").textContent =
      `${clock(event.start_seconds)}${event.end_seconds != null ? `–${clock(event.end_seconds)}` : ""}`;
    $("selectionText").textContent = event.summary || "";
    $("selectionEvidence").textContent = [event.category, event.evidence_type]
      .filter(Boolean)
      .map((value) => value.replaceAll("_", " "))
      .join(" · ");
    $("selectionUncertainty").textContent = event.uncertainty || "";
    $("selectionUncertainty").hidden = !event.uncertainty;
  }
  function connectPlayer() {
    const video = safeHref(source.video_href),
      embed = previewUrl(source);
    if (video) {
      $("source-video").src = video;
      $("source-video").hidden = false;
      $("source-unavailable").hidden = true;
      $("source-video").addEventListener("timeupdate", () =>
        timeline?.setPosition($("source-video").currentTime),
      );
    } else if (embed) {
      const url = new URL(embed);
      if (source.youtube_id) {
        url.searchParams.set("enablejsapi", "1");
        url.searchParams.set("origin", location.origin);
      }
      $("sourcePlayer").src = url.href;
      $("sourcePlayer").hidden = false;
      $("source-unavailable").hidden = true;
      if (source.youtube_id) {
        window.onYouTubeIframeAPIReady = () => {
          player = new window.YT.Player("sourcePlayer", {
            events: {
              onReady() {
                playerReady = true;
              },
              onError() {
                playerReady = false;
                $("playback-state").textContent =
                  "Open source on YouTube if embedded playback is unavailable";
              },
            },
          });
        };
        const script = document.createElement("script");
        script.src = "https://www.youtube.com/iframe_api";
        document.head.append(script);
        setInterval(() => {
          if (playerReady && player.getPlayerState() === 1)
            timeline?.setPosition(player.getCurrentTime());
        }, 500);
      } else if (url.hostname === "fast.wistia.net") {
        // Published iframe API: https://docs.wistia.com/docs/javascript-player-api
        const frame = $("sourcePlayer");
        frame.classList.add("wistia_embed");
        frame.name = "wistia_embed";
        window._wq = window._wq || [];
        window._wq.push({
          id: url.pathname.split("/").pop(),
          onReady(video) {
            player = video;
            playerReady = true;
            $("playback-state").textContent =
              "Publisher player · timeline seeks to source time";
            video.bind("timechange", (seconds) =>
              timeline?.setPosition(Math.min(seconds, duration)),
            );
          },
        });
        const script = document.createElement("script");
        script.src = "https://fast.wistia.net/assets/external/E-v1.js";
        script.async = true;
        script.onerror = () => {
          $("playback-state").textContent =
            "Player controls unavailable; inspect the selected time on the publisher recording.";
        };
        document.head.append(script);
      }
    }
  }
  async function init() {
    const catalog = await read("/cases/catalog.json");
    if (
      catalog.schema_version !== 1 ||
      !Array.isArray(catalog.cases) ||
      !catalog.cases.length
    )
      throw new Error("Unsupported catalog");
    const query = new URLSearchParams(location.search);
    const item =
      catalog.cases.find((item) => item.id === query.get("case")) ||
      catalog.cases[0];
    for (const candidate of catalog.cases) {
      const option = document.createElement("option");
      option.value = candidate.id;
      option.textContent = candidate.title;
      $("recording-picker").append(option);
    }
    $("recording-picker").value = item.id;
    $("recording-picker").addEventListener("change", () => {
      location.href = `/cases/?case=${encodeURIComponent($("recording-picker").value)}`;
    });
    $("case-title").textContent = item.title;
    $("case-summary").textContent = item.summary || "";
    $("workspace-title").textContent = item.title;
    source = item.source || {};
    duration = source.duration_seconds;
    $("source-link").href = sourceUrl() || "/";
    $("case-workspace").hidden = false;
    connectPlayer();
    if (item.analysis_href) {
      const data = await read(item.analysis_href);
      if (
        !Array.isArray(data.analysis?.events) ||
        !Number.isFinite(data.source?.duration_seconds)
      )
        throw new Error("Unsupported timeline envelope");
      duration = data.source.duration_seconds;
      $("timeline-section").hidden = false;
      timeline = createDocumentaryTimeline({
        data,
        onSelect: selectEvent,
        onSeek: seek,
      });
      for (const category of CATEGORIES) {
        const option = document.createElement("option");
        option.value = category;
        option.textContent = category.replaceAll("_", " ");
        $("eventCategory").append(option);
      }
      const apply = () =>
        timeline.applyFilters({
          category: $("eventCategory").value,
          search: $("eventSearch").value,
        });
      $("eventCategory").addEventListener("change", apply);
      $("eventSearch").addEventListener("input", apply);
      if (query.get("story")) {
        $("eventSearch").value = query.get("story");
        apply();
      }
      for (const thread of data.analysis.patient_threads || []) {
        const block = document.createElement("article");
        const h = document.createElement("h4");
        h.textContent = thread.label || thread.id;
        const p = document.createElement("p");
        p.textContent =
          thread.continuity_basis || "Continuity not established.";
        block.append(h, p);
        $("threadDetails").append(block);
      }
      if (data.content_review?.findings?.length) {
        $("content-review").hidden = false;
        $("content-review-title").textContent =
          `${data.content_review.findings.length} known issues in the first-pass output`;
        $("content-review-scope").textContent = data.content_review.scope || "";
        for (const finding of data.content_review.findings) {
          const li = document.createElement("li");
          const p = document.createElement("p");
          p.textContent = finding.note;
          li.append(p);
          for (const id of finding.event_ids || []) {
            const event = data.analysis.events.find((item) => item.id === id);
            if (!event) continue;
            const button = document.createElement("button");
            button.type = "button";
            button.className = "timestamp";
            button.textContent = `${id} · ${clock(event.start_seconds)}`;
            button.addEventListener("click", () => {
              selectEvent(event);
              seek(event.start_seconds);
            });
            li.append(button);
          }
          $("content-review-items").append(li);
        }
      }
      const pre = document.createElement("pre");
      pre.textContent = JSON.stringify(
        { source: data.source, run: data.run },
        null,
        2,
      );
      $("case-record").append(pre);
    } else {
      $("timeline-unavailable").hidden = false;
      $("seek-controls").hidden = true;
    }
    $("case-duration").textContent = Number.isFinite(duration)
      ? `${clock(duration)} · source duration`
      : "Duration not established";
    $("sourceEnd").textContent = clock(duration);
    const inspections = Array.isArray(item.inspections) ? item.inspections : [];
    if (!inspections.length) {
      $("inspection-output").textContent =
        "No second-pass inspection has been published for this recording.";
      $("inspection-jump").textContent = "Inspection availability ↓";
    } else {
      const picker = $("inspection-picker");
      for (const inspection of inspections) {
        const option = document.createElement("option");
        option.value = inspection.case_id;
        option.textContent = inspection.label || inspection.case_id;
        picker.append(option);
      }
      $("inspection-picker-label").hidden = false;
      if (inspections.some((entry) => entry.case_id === query.get("story")))
        picker.value = query.get("story");
      const show = async () => {
        const selected = inspections.find(
          (entry) => entry.case_id === picker.value,
        );
        try {
          renderInspection($("inspection-output"), await read(selected.href), {
            onSeek: seek,
          });
          const records = document.createElement("p");
          for (const [href, label] of [
            [selected.href, "Open saved evidence JSON"],
            [selected.provenance_href, "Selection and recovery record"],
          ]) {
            const safe = safeHref(href);
            if (!safe || !safe.startsWith("/")) continue;
            if (records.childElementCount) records.append(" · ");
            const link = document.createElement("a");
            link.href = safe;
            link.textContent = label;
            records.append(link);
          }
          $("inspection-output").append(records);
        } catch {
          $("inspection-output").textContent =
            "This saved inspection is unavailable or incomplete. No replacement output was generated.";
        }
      };
      picker.addEventListener("change", show);
      await show();
    }
    if (location.hash === "#inspection")
      $("inspection").scrollIntoView({ block: "start" });
  }
  init().catch(() => {
    $("case-error").hidden = false;
    $("inspection-output").textContent = "Saved evidence unavailable.";
  });
}
