"""Expose prepared-video reports using exact source coverage from the manifest.

TRACER's minute window treats the final minute as inclusive, while its report
tools treat the same endpoint as exclusive. This adapter changes only the two
report handlers; their declarations and the saved report bodies stay unchanged.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import math
from pathlib import Path
import re


HANDLERS = ("list_hourly_reports", "get_hourly_report")


def _clip_hours(manifest):
    hours = {}
    seen = set()
    for clip in manifest["clips"]:
        clock = datetime.fromisoformat(clip["synthetic_minute_utc"].replace("Z", "+00:00"))
        if clock.utcoffset() is None:
            raise ValueError("Clip indexing timestamps must include their UTC offset.")
        clock = clock.astimezone(timezone.utc)
        start, end = clip["source_start_seconds"], clip["source_end_seconds"]
        if (clock.second or clock.microsecond or clock in seen
                or any(type(v) not in {int, float} or not math.isfinite(v) for v in (start, end))
                or start < 0 or not 0 < end - start <= 60):
            raise ValueError("Expected unique minute-indexed clips with positive coverage of at most 60 seconds.")
        seen.add(clock)
        hours.setdefault((clock.strftime("%Y-%m-%d"), clock.hour), []).append((clock, start, end))
    if not hours:
        raise ValueError("Report coverage requires at least one source clip.")
    return {key: sorted(clips) for key, clips in hours.items()}


def _seconds(value):
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _coverage_prefix(clips):
    intervals = []
    for _, start, end in clips:
        if intervals and abs(intervals[-1][1] - start) < 1e-6:
            intervals[-1] = (intervals[-1][0], end)
        else:
            intervals.append((start, end))
    ranges = ", ".join(f"[{_seconds(start)}, {_seconds(end)})" for start, end in intervals)
    total = sum(end - start for _, start, end in clips)
    clock, start, end = clips[-1]
    partial = (f" Final index minute {clock:%H:%M} contains only {_seconds(end - start)} seconds of source video."
               if end - start < 60 else "")
    return (f"> SOURCE COVERAGE: source-relative intervals {ranges} seconds; {_seconds(total)} seconds supplied."
            f"{partial} Hour and minute labels are indexing bins, not a claim of continuous clinical observation."
            " Only the stated intervals have supplied video. The saved report below is unchanged.\n\n")


def adapt_report_tools(registry, manifest, store):
    """Return a copied registry and provenance for the two adapted handlers.

    Only the manifest's video-only case is adapted. Other patient requests
    retain their existing handler behavior. No file or upstream module changes.
    """
    from tracer.tools.report import REPORT_FILENAME_RE

    patient_id = manifest["patient_id"]
    if (manifest.get("clinical_data_supplied") is not False
            or not isinstance(patient_id, str) or not re.fullmatch(r"[A-Za-z0-9_]+", patient_id)):
        raise ValueError("Expected a prepared video-only case with a valid identifier.")
    hours = _clip_hours(manifest)
    directory = Path(store).resolve() / "reports" / patient_id
    adapted = dict(registry)

    def list_reports(args, pat_id, model):
        if (args.get("pat_id") or pat_id) != patient_id or set(args) - {"pat_id"}:
            return registry["list_hourly_reports"].handler(args, pat_id, model)
        reports = []
        if directory.is_dir():
            for path in sorted(directory.iterdir()):
                match = REPORT_FILENAME_RE.fullmatch(path.name)
                if not path.is_file() or not match:
                    continue
                date, hour = match.group("date"), int(match.group("hour"))
                if (date, hour) in hours:
                    reports.append({"date": date, "hour": hour})
        return {"pat_id": patient_id, "reports": reports}

    def get_report(args, pat_id, model):
        if (args.get("pat_id") or pat_id) != patient_id or set(args) - {"pat_id", "date", "hour"}:
            return registry["get_hourly_report"].handler(args, pat_id, model)
        date, hour = args.get("date"), args.get("hour")
        if not isinstance(date, str) or type(hour) is not int or (date, hour) not in hours:
            return {"error": "No supplied source clips cover that report hour."}
        path = directory / f"hour_{date}_{hour:02d}.md"
        if not path.is_file():
            return {"error": f"Report not found: {path.name}"}
        # decode() preserves CRLF and other original line endings in the body.
        body = path.read_bytes().decode("utf-8")
        if not body.strip():
            return {"error": f"Report is empty: {path.name}"}
        return {"pat_id": patient_id, "date": date, "hour": hour,
                "markdown": _coverage_prefix(hours[(date, hour)]) + body}

    for name, handler in zip(HANDLERS, (list_reports, get_report)):
        adapted[name] = replace(registry[name], handler=handler)
    provenance = {"name": "prepared_video_report_coverage", "file": Path(__file__).name,
                  "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "handlers": list(HANDLERS),
                  "change": "Use manifest clip intervals for report discovery and exact partial-minute coverage; preserve declarations and saved report bodies."}
    return adapted, provenance
