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

const evidenceText = (value) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
const conciseEvidence = (value, limit = 76) => {
  const text = evidenceText(value);
  if (text.length <= limit) return text;
  const head = text.slice(0, limit - 1);
  return `${head.replace(/\s+\S*$/, "") || head}…`;
};
const overlayMetadata = /\b(?:jomi|watermark|logo|copyright|accelerated sequence|playback speed|slow motion)\b|©|https?:\/\/|www\./i;
function clipEvidence(clip) {
  const event = evidenceText(clip.source_event?.summary);
  if (event) return { text: event, source: "Index event" };
  const observations = clip.observations || [];
  const screenTitles = new Map();
  for (const row of observations) {
    for (const text of new Set((row.on_screen_text || []).map(evidenceText))) {
      if (text.length > 3 && text.length <= 220 && !overlayMetadata.test(text))
        screenTitles.set(text, (screenTitles.get(text) || 0) + 1);
    }
  }
  const onScreen = [...screenTitles].sort((a, b) => b[1] - a[1])[0]?.[0];
  if (onScreen) return { text: onScreen, source: "On-screen text" };
  const action = observations
    .flatMap((row) => row.visible_actions || [])
    .map(evidenceText)
    .find(Boolean);
  return { text: action || "", source: action ? "Saved visible action" : "" };
}

export function renderInspection(
  container,
  data,
  { onSeek = () => {}, viewState = {} } = {},
) {
  const supported =
    (data?.schema_version === 1 && data.kind === "case_video_inspection") ||
    (data?.schema_version === 2 && data.kind === "parallel_case_inspection");
  if (!supported || !Array.isArray(data.clips))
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
  const details = (parent, label, value) => {
    const item = node("details", null, "trace-details");
    item.append(
      node("summary", label),
      node("pre", JSON.stringify(value, null, 2)),
    );
    parent.append(item);
  };
  const seek = (seconds, label = clock(seconds)) => {
    const button = node("button", label, "timestamp");
    button.type = "button";
    button.dataset.sourceSeek = "";
    button.disabled = !Number.isFinite(seconds) || seconds < 0;
    button.addEventListener("click", () => onSeek(seconds));
    return button;
  };
  const cropsFor = (clip) =>
    Array.isArray(clip.crops)
      ? clip.crops
      : clip.crop_analysis
        ? [clip.crop_analysis]
        : [];
  const thumb = (parent, href, alt) => {
    const safe = safeHref(href);
    if (!safe) return false;
    const img = node("img");
    img.src = safe;
    img.alt = alt;
    img.loading = "lazy";
    parent.append(img);
    return true;
  };
  let selectedClipId, selectedEvidenceKey;
  container.querySelectorAll("video").forEach((video) => video.pause());
  container.replaceChildren();
  const strip = node("div", null, "clip-strip");
  strip.setAttribute("role", "group");
  strip.setAttribute("aria-label", "Select a clip");
  const workspace = node("section", null, "clip-workspace");
  workspace.setAttribute("aria-label", "Selected clip evidence");
  container.append(strip, workspace);
  const cards = data.clips.map((clip, index) => {
    const evidence = clipEvidence(clip);
    const button = node("button", null, "clip-card");
    button.type = "button";
    button.dataset.clipId = clip.id;
    if (evidence.text) {
      button.title = `${evidence.source}: ${evidence.text}`;
      button.setAttribute("aria-label", `Clip ${index + 1}, ${clip.id}. ${evidence.source}: ${evidence.text}. ${clock(clip.source_interval?.start_seconds)}–${clock(clip.source_interval?.end_seconds)}. ${statusLabel(clip.status)}.`);
    }
    const cover = node("span", null, "clip-cover");
    if (!thumb(cover, clip.frame_checks?.[0]?.image_href, ""))
      cover.append(node("span", "▶", "clip-play-icon"));
    button.append(
      cover,
      node("span", `CLIP ${index + 1}`, "eyebrow"),
      ...(evidence.text
        ? [node("b", conciseEvidence(evidence.text), "clip-evidence-title")]
        : []),
      node(
        "strong",
        `${clock(clip.source_interval?.start_seconds)}–${clock(clip.source_interval?.end_seconds)}`,
      ),
      node(
        "span",
        `${clip.frame_checks?.length || 0} frames · ${cropsFor(clip).length} crops`,
        "clip-count",
      ),
      node("span", statusLabel(clip.status), "clip-status"),
    );
    button.addEventListener("click", () => selectClip(index));
    strip.append(button);
    return button;
  });
  function selectClip(index) {
    const clip = data.clips[index];
    if (!clip) return;
    selectedClipId = clip.id;
    const evidence = clipEvidence(clip);
    for (const video of workspace.querySelectorAll("video")) video.pause();
    cards.forEach((card, i) =>
      card.setAttribute("aria-pressed", String(i === index)),
    );
    workspace.replaceChildren();
    const header = node("div", null, "selected-clip-heading");
    const heading = node("h3", evidence.text ? conciseEvidence(evidence.text, 110) : `Clip ${index + 1}`);
    heading.title = evidence.text ? `${evidence.source}: ${evidence.text}` : clip.id;
    if (evidence.text) heading.setAttribute("aria-label", evidence.text);
    heading.dataset.clipId = clip.id;
    header.append(
      heading,
      seek(clip.source_interval?.start_seconds, "Open in full recording ↗"),
    );
    workspace.append(header);
    const mediaGrid = node("div", null, "clip-media-grid");
    const playback = node("section", null, "clip-playback");
    playback.append(node("h4", "Clip"));
    const videoHref = safeHref(clip.media?.clip?.video_href || clip.video_href);
    if (videoHref) {
      const video = node("video");
      video.src = videoHref;
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      video.setAttribute("aria-label", `Clip ${index + 1} source footage${evidence.text ? `: ${evidence.text}` : ""}`);
      if (
        viewState?.clipId === clip.id &&
        Number.isFinite(viewState.videoTime) &&
        viewState.videoTime >= 0
      ) {
        video.addEventListener(
          "loadedmetadata",
          () => {
            video.currentTime = Math.min(
              viewState.videoTime,
              video.duration || viewState.videoTime,
            );
            if (viewState.videoPlaying) video.play().catch(() => {});
          },
          { once: true },
        );
      }
      const position = node(
        "p",
        `Source ${clock(clip.source_interval?.start_seconds)}`,
        "clip-clock",
      );
      video.addEventListener("timeupdate", () => {
        const offset =
          clip.source_excerpt?.source_offset_seconds ??
          clip.source_interval?.start_seconds;
        position.textContent = `Source ${clock(offset + video.currentTime)}`;
      });
      playback.append(video, position);
    } else {
      const source = node("button", null, "clip-source-link");
      source.type = "button";
      source.dataset.sourceSeek = "";
      thumb(
        source,
        clip.frame_checks?.[0]?.image_href,
        "Selected source frame",
      );
      source.append(
        node("span", "▶ Play this interval in the original recording"),
      );
      source.addEventListener("click", () =>
        onSeek(clip.source_interval?.start_seconds),
      );
      playback.append(
        source,
        node(
          "p",
          "A separate clip file is not published for this run.",
          "clip-clock",
        ),
      );
    }
    const gallery = node("section", null, "evidence-gallery");
    gallery.append(node("h4", "Frames & crops"));
    const items = [
      ...(clip.frame_checks || []).map((frame) => ({
        kind: "Frame",
        index: frame.frame_index,
        seconds: frame.decoded_source_seconds,
        href: frame.image_href,
        description: frame.image_observation?.visible_description,
        label: evidenceText(frame.image_observation?.visible_description) || evidenceText(frame.video_proposal?.visible_reason),
        labelSource: frame.image_observation?.visible_description ? "Saved frame finding" : "Frame proposal",
        uncertainty: frame.image_observation?.uncertainty,
        data: frame,
      })),
      ...cropsFor(clip).map((crop) => ({
        kind: "Crop",
        index: crop.frame_index,
        seconds: crop.source_seconds,
        href: crop.image_href,
        description: crop.observation?.visible_description,
        label: (crop.observation?.added_visible_detail || []).map(evidenceText).find(Boolean) || evidenceText(crop.observation?.visible_description),
        labelSource: "Saved crop finding",
        uncertainty: crop.observation?.not_established?.join(" "),
        data: crop,
      })),
    ].sort((a, b) => a.index - b.index || (a.kind === "Frame" ? -1 : 1));
    const focused = node("div", null, "selected-evidence");
    const thumbnails = node("div", null, "evidence-thumbnails");
    thumbnails.setAttribute("role", "group");
    thumbnails.setAttribute("aria-label", "Choose a source frame or crop");
    const buttons = items.map((item, i) => {
      const button = node("button", null, "evidence-thumb");
      button.type = "button";
      const label = `${item.kind === "Crop" ? "Source crop" : item.kind} ${item.index + 1}`;
      if (!thumb(button, item.href, ""))
        button.append(node("span", "Image unavailable", "image-placeholder"));
      button.append(node("span", label));
      if (item.label) button.append(node("span", conciseEvidence(item.label, 44), "evidence-caption"));
      button.setAttribute("aria-label", `${label} at ${clock(item.seconds)}${item.label ? `. ${item.labelSource}: ${item.label}` : ""}`);
      if (item.label) button.title = `${item.labelSource}: ${item.label}`;
      button.addEventListener("click", () => selectEvidence(i));
      thumbnails.append(button);
      return button;
    });
    function selectEvidence(i) {
      const item = items[i];
      focused.replaceChildren();
      selectedEvidenceKey = `${item.kind}-${item.index}`;
      buttons.forEach((button, j) =>
        button.setAttribute("aria-pressed", String(i === j)),
      );
      const figure = node("figure");
      const href = safeHref(item.href);
      if (href) {
        const link = node("a");
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        thumb(
          link,
          href,
          `Actual source ${item.kind.toLowerCase()} ${item.index + 1} at ${clock(item.seconds)}${item.label ? `. ${item.labelSource}: ${item.label}` : ""}`,
        );
        figure.append(link);
      } else
        figure.append(
          node(
            "p",
            "Image is not published here. Inspect its source timestamp.",
            "unpublished-image",
          ),
        );
      const caption = node("figcaption");
      caption.append(
        node("strong", `${item.kind === "Crop" ? "Source crop" : item.kind} ${item.index + 1}${item.label ? ` · ${item.labelSource === "Frame proposal" ? "Proposed view: " : ""}${conciseEvidence(item.label, 64)}` : ""}`),
        seek(item.seconds),
      );
      figure.append(caption);
      focused.append(figure);
      const finding = node("div", null, "image-finding");
      finding.dataset.expanded = "false";
      paragraph(
        finding,
        null,
        item.description || "No completed image finding is available.",
      );
      paragraph(finding, "Uncertainty", item.uncertainty);
      const expand = node("button", "Read finding", "finding-toggle");
      expand.type = "button";
      expand.setAttribute("aria-expanded", "false");
      expand.addEventListener("click", () => {
        const expanded = finding.dataset.expanded !== "true";
        finding.dataset.expanded = String(expanded);
        expand.setAttribute("aria-expanded", String(expanded));
        expand.textContent = expanded ? "Show less" : "Read finding";
      });
      focused.append(finding, expand);
      const preview = clip.media?.previews?.find(
        (preview) => preview.frame_index === item.index,
      );
      if (item.kind === "Frame" && safeHref(preview?.preview_href)) {
        const motion = node("details", null, "motion-preview");
        motion.append(node("summary", "Show nearby source motion"));
        thumb(
          motion,
          preview.preview_href,
          `Source motion near ${clock(item.seconds)}`,
        );
        focused.append(motion);
      }
      details(focused, "Image details", item.data);
    }
    gallery.append(focused, thumbnails);
    if (items.length) {
      const restored =
        viewState?.clipId === clip.id
          ? items.findIndex(
              (item) => `${item.kind}-${item.index}` === viewState.evidenceKey,
            )
          : -1;
      selectEvidence(restored < 0 ? 0 : restored);
    } else
      gallery.append(
        node(
          "p",
          `No source frames are available. ${statusLabel(clip.crop_status || clip.status)}.`,
          "loading-note",
        ),
      );
    mediaGrid.append(playback, gallery);
    workspace.append(mediaGrid);
    const observations = node("details", null, "observation-details");
    observations.append(
      node(
        "summary",
        `Clip findings · ${clip.observations?.length || 0} observations`,
      ),
    );
    const list = node("div", null, "inspection-observations");
    for (const event of clip.observations || []) {
      const row = node("article", null, "inspection-observation");
      row.append(
        seek(
          event.source_start_seconds,
          `${clock(event.source_start_seconds)}–${clock(event.source_end_seconds)}`,
        ),
      );
      for (const [label, key] of [
        ["Visible", "visible_actions"],
        ["Spoken or narrated", "audible_or_narrated"],
        ["On screen", "on_screen_text"],
      ]) {
        if (event[key]?.length) paragraph(row, label, event[key].join(" "));
      }
      paragraph(row, "Uncertainty", event.uncertainty);
      if (event.visible_staff_count != null || event.staff_count_basis) {
        paragraph(row, "Visible staff in this view", event.visible_staff_count ?? "Not established");
        paragraph(row, "Count basis", event.staff_count_basis);
      }
      list.append(row);
    }
    observations.append(list);
    workspace.append(observations);
    details(workspace, "Clip details · prompts, usage and provenance", clip);
  }
  if (data.clips.length) {
    const restored = data.clips.findIndex(
      (clip) => clip.id === viewState?.clipId,
    );
    selectClip(restored < 0 ? 0 : restored);
  } else
    workspace.append(node("p", "No clips have completed yet.", "loading-note"));
  const audit = node("details", null, "inspection-audit");
  audit.append(node("summary", "Run details"));
  paragraph(audit, "Status", statusLabel(data.status));
  paragraph(
    audit,
    "Reported usage",
    `${count(data.run?.reported_tokens)} tokens`,
  );
  if (data.run?.usage_complete === false)
    paragraph(
      audit,
      null,
      "Accounting incomplete: some usage was not reported.",
    );
  if (data.recovery)
    paragraph(
      audit,
      "Format recovery",
      `Original run: ${data.recovery.original_status}. Saved output was replayed with a recorded format correction; ${count(data.recovery.new_generation_requests)} new requests.`,
    );
  paragraph(
    audit,
    null,
    "Model observations are unscored. Source pixels are not reconstructed anatomy.",
  );
  audit.append(
    node(
      "pre",
      JSON.stringify(
        {
          source: data.source,
          plan: data.plan,
          run: data.run,
          recovery: data.recovery ?? null,
        },
        null,
        2,
      ),
    ),
  );
  container.append(audit);
  return {
    selectClip,
    getState() {
      const video = workspace.querySelector("video");
      return {
        clipId: selectedClipId,
        evidenceKey: selectedEvidenceKey,
        videoTime: video?.currentTime,
        videoPlaying: video ? !video.paused : false,
      };
    },
  };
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
        option.value = inspection.id || inspection.case_id;
        option.textContent = inspection.label || inspection.case_id;
        picker.append(option);
      }
      $("inspection-picker-label").hidden = false;
      const requested = inspections.find(
        (entry) => entry.id === query.get("attempt") &&
          (!query.get("story") || entry.case_id === query.get("story")),
      ) || inspections.find((entry) => entry.case_id === query.get("story")) || inspections[0];
      picker.value = requested.id || requested.case_id;
      let inspectionRevision = 0;
      const show = async () => {
        const revision = ++inspectionRevision;
        const selected = inspections.find(
          (entry) => (entry.id || entry.case_id) === picker.value,
        );
        $("inspection-output")
          .querySelectorAll("video")
          .forEach((video) => video.pause());
        $("inspection-output").textContent = "Loading selected inspection…";
        try {
          const data = await read(selected.href);
          if (revision !== inspectionRevision) return;
          renderInspection($("inspection-output"), data, { onSeek: seek });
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
          if (revision !== inspectionRevision) return;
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
