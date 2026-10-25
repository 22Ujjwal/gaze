/** Adapt persisted hosted tasks to the same evidence viewer used by saved cases. */
export function inspectionFromHosted(data) {
  if (data?.workflow !== "parallel_inspection" || !Array.isArray(data.tasks))
    return null;
  const tasks = data.tasks;
  const indexedEvents = tasks.find(
    (task) => task.kind === "whole_video" && task.status === "completed",
  )?.result?.events || [];
  const artifacts = Array.isArray(data.artifacts) ? data.artifacts : [];
  const terminal = [
    "completed",
    "incomplete",
    "failed",
    "cancelled",
    "budget_exceeded",
  ].includes(data.status);
  const mediaHref = (asset) => {
    const url = asset?.media_url;
    return data.media_retained !== false &&
      typeof url === "string" &&
      /^[A-Za-z0-9_-]+$/.test(data.job_id) &&
      url.startsWith(`/api/hosted/jobs/${data.job_id}/media/`) &&
      /^\/api\/hosted\/jobs\/[A-Za-z0-9_-]+\/media\/[A-Za-z0-9_-]+$/.test(url)
      ? url
      : null;
  };
  const clips = tasks
    .filter((task) => task.kind === "clip")
    .map((task) => {
      const selection = data.selection?.clips?.find((clip) => clip.id === task.id);
      const sourceEvent = indexedEvents.find(
        (event) => selection?.event_id != null && event.id === selection.event_id,
      );
      const children = tasks.filter(
        (child) => child.clip_id === task.id && child.id !== task.id,
      );
      const related = [task, ...children];
      const frameTask = children.find((child) => child.kind === "frames");
      const cropTasks = children.filter((child) => child.kind === "crop");
      // Completed parents acquire their downstream tasks on the next poll.
      const awaitingFrames =
        task.status === "completed" &&
        task.result?.keyframes?.length > 0 &&
        !frameTask;
      const expectedCrops = (frameTask?.result?.frames || []).filter(
        (frame) => frame.region != null,
      ).length;
      const awaitingCrops =
        frameTask?.status === "completed" && expectedCrops > cropTasks.length;
      const pendingExpansion = awaitingFrames || awaitingCrops;
      const expansionStatus = terminal ? "incomplete" : "preparing";
      const frames = artifacts
        .filter((asset) => asset.kind === "frame" && asset.clip_id === task.id)
        .map((asset) => {
          const match = asset.id.match(/-(\d+)$/);
          if (!match) return null;
          const index = Number(match[1]);
          return {
            frame_index: index,
            image_href: mediaHref(asset),
            sha256: asset.sha256,
            width: asset.width,
            height: asset.height,
            requested_source_seconds: asset.requested_source_seconds,
            decoded_source_seconds: asset.source_seconds,
            video_proposal: task.result?.keyframes?.[index] ?? null,
            image_observation:
              frameTask?.result?.frames?.find(
                (frame) => frame.frame_index === index,
              ) ?? null,
            verification_status: frameTask?.status || "not_started",
          };
        })
        .filter(Boolean)
        .sort((a, b) => a.frame_index - b.frame_index);
      const crops = artifacts
        .filter((asset) => asset.kind === "crop" && asset.clip_id === task.id)
        .map((asset) => {
          const cropTask = children.find((child) => child.id === asset.id);
          const parent = artifacts.find(
            (parent) => parent.id === asset.parent_artifact_id,
          );
          const index = parent?.id.match(/-(\d+)$/)?.[1];
          if (index == null) return null;
          return {
            frame_index: Number(index),
            source_seconds: asset.source_seconds,
            image_href: mediaHref(asset),
            sha256: asset.sha256,
            box_2d: asset.box_2d,
            pixel_xyxy: asset.pixel_xyxy,
            observation: cropTask?.result ?? null,
            status: cropTask?.status || "not_started",
          };
        })
        .filter(Boolean);
      const failed = related.some((row) =>
        [
          "failed",
          "incomplete",
          "attention_required",
          "budget_exceeded",
          "cancelled",
        ].includes(row.status),
      );
      const status = failed
        ? "incomplete"
        : pendingExpansion
          ? expansionStatus
          : related.every((row) => row.status === "completed")
            ? "completed"
            : "running";
      const clipAsset = artifacts.find(
        (asset) => asset.kind === "clip" && asset.clip_id === task.id,
      );
      return {
        id: task.id,
        source_event: sourceEvent ?? null,
        status,
        source_interval: {
          start_seconds: task.source_start_seconds,
          end_seconds: task.source_end_seconds,
        },
        media: {
          clip: { video_href: mediaHref(clipAsset), sha256: clipAsset?.sha256 },
        },
        observations: (task.result?.observations || []).map((row) => ({
          ...row,
          source_start_seconds: task.source_start_seconds + row.start_seconds,
          source_end_seconds: task.source_start_seconds + row.end_seconds,
        })),
        continuity_limits: task.result?.continuity_limits || [],
        frame_checks: frames,
        crops,
        crop_status: awaitingCrops
          ? expansionStatus
          : cropTasks.length > 0
            ? "requested"
            : frameTask?.status === "completed"
              ? "no_region_proposed"
              : "not_started",
        stages: related,
      };
    });
  return {
    schema_version: 2,
    kind: "parallel_case_inspection",
    status: data.status,
    clips,
    source: data.source,
    plan: { protocol: data.protocol, selection: data.selection },
    run: {
      reported_tokens: data.usage?.reported_total_tokens,
      usage_complete: data.usage?.usage_complete,
      generation_slots_started: data.usage?.generation_attempts,
      scored: false,
    },
  };
}
