#!/usr/bin/env python3
"""Build local provenance and publishable text fixtures for The Pitt season runs."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "data" / "local"
SOURCE_DIR = LOCAL / "source-media"
ORIGINAL_DIR = ROOT / "the pitt"
PUBLIC = ROOT / "web" / "tracer" / "season.json"
MANIFEST = LOCAL / "the-pitt-season-01-manifest.json"

EPISODES = {
    "s01e01": ("7:00 A.M.", "01"),
    "s01e02": ("8:00 A.M.", "02"),
    "s01e03": ("9:00 A.M.", "03"),
    "s01e04": ("10:00 A.M.", "04"),
    "s01e05": ("11:00 A.M.", "05"),
    "s01e06": ("12:00 P.M.", "06"),
}
RANGE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?)\s*[–-]\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?)"
)
ITEM = re.compile(r"(?ms)^\s*\d+\.\s+\*\*(?P<head>.+?)\*\*\s*(?P<body>.*?)(?=^\s*\d+\.\s+\*\*|\Z)")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def media(path: Path) -> dict:
    output = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height",
        "-of", "json", str(path),
    ], check=True, capture_output=True, text=True)
    value = json.loads(output.stdout)
    return {
        "duration_seconds": round(float(value["format"]["duration"]), 3),
        "size_bytes": int(value["format"]["size"]),
        "streams": value.get("streams", []),
    }


def seconds(value: str) -> float:
    parts = [float(part) for part in value.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def plain(value: str) -> str:
    value = re.sub(r"(?m)^\s*[-*]\s+\*\*[^*]+:\*\*\s*", "", value)
    value = re.sub(r"(?m)^\s*[-*]\s+", "", value)
    value = re.sub(r"\*\*|\*|`", "", value)
    return re.sub(r"\s+", " ", value).strip()


def report_markdown(value: str) -> str:
    """Prevent wall-clock labels such as 7:00 AM from becoming seek controls."""
    return re.sub(
        r"(?i)\b(\d{1,2}):(\d{2})(?=\s*(?:A\.?M\.?|P\.?M\.?))",
        lambda match: f"{match.group(1)}\u2060:\u2060{match.group(2)}",
        value,
    )


def short_title(title: str) -> str:
    if len(title) <= 34:
        return title
    clipped = title[:34].rsplit(" ", 1)[0]
    return f"{clipped}…"


def parse_events(markdown: str, duration: float) -> list[dict]:
    section_match = re.search(
        r"(?ms)^###\s+Chronological Events\s*(?P<body>.*?)(?=^###\s+(?:What|Limitations)|\Z)",
        markdown,
    )
    if not section_match:
        raise ValueError("Chronological Events section not found")
    events = []
    for item in ITEM.finditer(section_match.group("body")):
        ranges = list(RANGE.finditer(item.group("head")))
        if not ranges:
            continue
        title = item.group("head")[ranges[-1].end():].lstrip(" :|–-").strip()
        summary = plain(item.group("body"))
        events.append({
            "start_seconds": seconds(ranges[0].group("start")),
            "end_seconds": min(duration, seconds(ranges[-1].group("end"))),
            "short_title": short_title(title),
            "title": title,
            "tags": ["saved model observation"],
            "summary": summary,
        })
    if not events:
        raise ValueError("No timestamped events found")
    return events


def completed_run(number: str) -> Path:
    candidates = []
    for path in LOCAL.glob(f"the-pitt-s01e{number}-whole-argon-20261025*"):
        result_path = path / "result.json"
        if result_path.exists() and json.loads(result_path.read_text())["status"] == "completed":
            candidates.append(path)
    if not candidates:
        raise ValueError(f"No completed run for S01E{number}")
    return sorted(candidates, key=lambda path: path.stat().st_mtime)[-1]


def main() -> int:
    existing_e04 = json.loads((ROOT / "web" / "tracer" / "whole-video.json").read_text())
    public_episodes = []
    local_episodes = []
    for episode_id, (clock, number) in EPISODES.items():
        original = next(ORIGINAL_DIR.glob(f"The Pitt - S01E{number} -*.mkv"))
        remux = SOURCE_DIR / f"the-pitt-s01e{number}-remux.mp4"
        browser = SOURCE_DIR / f"the-pitt-s01e{number}-browser.mp4"
        run_dir = completed_run(number)
        result = json.loads((run_dir / "result.json").read_text())
        analysis = (run_dir / "analysis.md").read_text()
        duration = float(result["source"]["duration_seconds"])
        usage = result["usage_metadata"] or {}
        prompt_tokens = int(usage.get("prompt_token_count", 0))
        total_tokens = int(usage.get("total_token_count", 0))
        events = parse_events(analysis, duration)
        report = {"markdown": report_markdown(analysis)}
        if episode_id == "s01e04":
            events = existing_e04["events"]
            report = existing_e04["report"]
        title = f"The Pitt — S01E{number} · {clock}"
        public_episodes.append({
            "id": episode_id,
            "source": {
                "title": title,
                "duration_seconds": duration,
                "sha256": result["source"]["sha256"],
                "published": False,
                "local_video": f"source-{episode_id}.mp4",
            },
            "model": result["model_served"],
            "analysis_mode": "whole_video_static",
            "clinical_data_supplied": False,
            "events": events,
            "report": report,
            "run": {
                "status": result["status"],
                "prompt_tokens": prompt_tokens,
                "output_tokens": total_tokens - prompt_tokens,
                "total_tokens": total_tokens,
                "remote_cleanup": "deletion_accepted" if result["file_cleanup"]["api_accepted"] else "deletion_failed",
                "finished_at_utc": result["finished_at_utc"],
            },
        })
        local_episodes.append({
            "id": episode_id,
            "title": title,
            "original": {"path": str(original.relative_to(ROOT)), "sha256": sha256(original), **media(original)},
            "analysis_source": {"path": str(remux.relative_to(ROOT)), "sha256": sha256(remux), **media(remux)},
            "browser_copy": {"path": str(browser.relative_to(ROOT)), "sha256": sha256(browser), **media(browser)},
            "run_directory": str(run_dir.relative_to(ROOT)),
            "artifacts": [str((run_dir / name).relative_to(ROOT)) for name in
                          ("analysis.md", "result.json", "prompt.txt", "model-calls.jsonl")],
        })
    public = {
        "schema_version": 1,
        "kind": "saved_whole_video_season",
        "title": "The Pitt — Season 1 saved analyses",
        "default_episode": "s01e04",
        "episodes": public_episodes,
    }
    manifest = {
        "schema_version": 1,
        "kind": "local_whole_video_season_archive",
        "source_video_published": False,
        "episodes": local_episodes,
    }
    PUBLIC.write_text(json.dumps(public, indent=2, ensure_ascii=False) + "\n")
    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"public": str(PUBLIC), "manifest": str(MANIFEST), "episodes": len(public_episodes)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
