"""Decode real synthetic videos to verify timing and exact crop provenance."""
import json
import subprocess

from imageio_ffmpeg import get_ffmpeg_exe
import pytest

from scripts.prepare_video import sha256_file
from scripts import video_evidence
from scripts.video_evidence import extract_evidence


def ffmpeg(*args):
    subprocess.run([get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin", "-n", *map(str, args)],
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("evidence-media")
    source = root / "quadrants.mp4"
    quadrants = ("drawbox=x=0:y=0:w=32:h=24:color=0xFF0000:t=fill,"
                 "drawbox=x=32:y=0:w=32:h=24:color=0x00FF00:t=fill,"
                 "drawbox=x=0:y=24:w=32:h=24:color=0x0000FF:t=fill,"
                 "drawbox=x=32:y=24:w=32:h=24:color=white:t=fill")
    ffmpeg("-f", "lavfi", "-i", "color=black:size=64x48:rate=10:duration=2",
           "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-vf", quadrants,
           "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv444p", "-c:a", "aac", "-shortest", source)
    return source


def rgb(path):
    return subprocess.check_output([get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin",
                                    "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])


def region(pixels, width, left, top, right, bottom):
    return b"".join(pixels[(y*width+left)*3:(y*width+right)*3] for y in range(top, bottom))


def test_fractional_times_audio_and_exact_source_pixel_crops(media, tmp_path):
    output = tmp_path / "evidence"
    result = extract_evidence(media, output, 0.2, 0.8, frame_times=[0.35, 0.6], boxes=[
        {"frame_index": 0, "box_2d": [0, 500, 500, 1000]},
        {"frame_index": 1, "box_2d": [100, 100, 200, 200]},
    ])
    assert result["status"] == "completed" and result["model_calls"] == 0
    assert result["source"]["sha256"] == sha256_file(media)
    assert json.loads((output / "manifest.json").read_text()) == result
    first, second = result["frames"]
    assert first["requested_source_seconds"] == .35
    assert first["decoded_source_seconds"] == .4
    assert second["decoded_source_seconds"] == .6
    assert (first["width"], first["height"]) == (64, 48)
    assert result["clip"]["has_audio"]
    assert result["clip"]["source_frame_count"] == 6
    assert result["clip"]["first_source_frame"]["decoded_source_seconds"] == .2
    assert result["clip"]["last_source_frame"]["decoded_source_seconds"] == .7
    assert result["crops"][0]["pixel_xyxy"] == [32, 0, 64, 24]
    assert result["crops"][1]["pixel_xyxy"] == [6, 4, 13, 10]
    for crop in result["crops"]:
        parent = result["frames"][crop["frame_index"]]
        pixels = rgb(output / parent["path"])
        assert rgb(output / crop["path"]) == region(pixels, parent["width"], *crop["pixel_xyxy"])
        assert crop["parent_frame_sha256"] == parent["sha256"]
    green = rgb(output / result["crops"][0]["path"])
    center = green[(12 * 32 + 16) * 3:(12 * 32 + 16) * 3 + 3]
    assert center[1] > 240 and center[0] < 10 and center[2] < 10
    for artifact in [*result["frames"], *result["crops"], result["clip"]]:
        assert sha256_file(output / artifact["path"]) == artifact["sha256"]


def test_variable_frame_rate_uses_decoded_timestamp_not_requested_time(tmp_path):
    source = tmp_path / "variable.mkv"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=1",
           "-vf", "select='eq(n,0)+eq(n,1)+eq(n,4)+eq(n,9)'", "-fps_mode", "vfr",
           "-c:v", "ffv1", source)
    result = extract_evidence(source, tmp_path / "vfr-evidence", 0, .95, frame_times=[.2, .85])
    assert [item["decoded_source_seconds"] for item in result["frames"]] == [.4, .9]
    assert result["clip"]["source_frame_count"] == 4
    assert not result["clip"]["has_audio"]


def test_rotation_is_applied_before_frame_and_box_coordinates(media, tmp_path):
    source = tmp_path / "rotated.mp4"
    ffmpeg("-display_rotation:v:0", "90", "-i", media, "-c", "copy", source)
    result = extract_evidence(source, tmp_path / "rotated-evidence", 0, .3,
                              boxes=[{"frame_index": 0, "box_2d": [0, 0, 500, 500]}])
    frame = result["frames"][0]
    assert (frame["width"], frame["height"]) == (48, 64)
    assert result["crops"][0]["pixel_xyxy"] == [0, 0, 24, 32]


def test_exclusive_end_never_substitutes_an_outside_frame(media, tmp_path):
    output = tmp_path / "no-frame"
    with pytest.raises(ValueError, match="No decoded"):
        extract_evidence(media, output, .35, .4)
    saved = json.loads((output / "manifest.json").read_text())
    assert saved["status"] == "failed" and saved["frames"] == []
    assert not (output / "frame-000.png").exists()


@pytest.mark.parametrize("start,end,times", [(-1, 1, None), (0, 0, None), (0, 301, None),
    (0, float("inf"), None), (0, 1, [1]), (0, 1, [-.1]), (0, 1, []), (0, 1, [True]),
    (0, 1, [0]*17), (0, 3, None)])
def test_invalid_intervals_and_frames_fail_before_output(media, tmp_path, start, end, times):
    output = tmp_path / "invalid"
    with pytest.raises(ValueError):
        extract_evidence(media, output, start, end, frame_times=times)
    assert not output.exists()


@pytest.mark.parametrize("box", [
    {"frame_index": 1, "box_2d": [0, 0, 500, 500]},
    {"frame_index": 0, "box_2d": [-1, 0, 500, 500]},
    {"frame_index": 0, "box_2d": [0, 0, 500, 1001]},
    {"frame_index": 0, "box_2d": [500, 0, 500, 500]},
    {"frame_index": 0, "box_2d": [0, float("nan"), 500, 500]},
    {"frame_index": True, "box_2d": [0, 0, 500, 500]},
    {"frame_index": 0, "box_2d": [0, 500, 500]},
])
def test_invalid_boxes_are_rejected_without_clamping(media, tmp_path, box):
    output = tmp_path / "invalid-box"
    with pytest.raises(ValueError):
        extract_evidence(media, output, 0, 1, boxes=[box])
    assert not output.exists()


def test_existing_output_is_never_reused(media, tmp_path):
    sentinel = tmp_path / "manifest.json"
    sentinel.write_text("preserve this original")
    with pytest.raises(ValueError, match="already exists"):
        extract_evidence(media, tmp_path, 0, 1)
    assert sentinel.read_text() == "preserve this original"


@pytest.mark.parametrize("suffix", ["ffconcat", "mp4", "mkv"])
def test_dependency_manifest_rejected_before_extraction_even_when_disguised(media, tmp_path, monkeypatch, suffix):
    # Previously only this listing was hashed. Changing part.mp4 between the
    # frame and clip decodes could produce inconsistent artifacts as completed.
    part = tmp_path / "part.mp4"
    part.write_bytes(media.read_bytes())
    source = tmp_path / f"source.{suffix}"
    source.write_text("ffconcat version 1.0\nfile part.mp4\nduration 2\n")
    initial_hash = sha256_file(source)
    original_run = video_evidence._run
    calls = []

    def replace_dependency_after_frame(*args):
        log = original_run(*args)
        calls.append(args)
        if len(calls) == 1:
            part.unlink()
            ffmpeg("-f", "lavfi", "-i", "color=red:size=64x48:rate=10:duration=2",
                   "-c:v", "libx264", "-pix_fmt", "yuv444p", part)
        return log

    monkeypatch.setattr(video_evidence, "_run", replace_dependency_after_frame)
    output = tmp_path / "rejected"
    with pytest.raises(ValueError, match="playlists and manifests are rejected"):
        extract_evidence(source, output, 0, .6)
    assert not calls and not output.exists()
    assert sha256_file(source) == initial_hash
    assert sha256_file(part) == sha256_file(media)


def test_source_format_is_detected_from_container_not_filename(media, tmp_path):
    source = tmp_path / "movie.data"
    source.write_bytes(media.read_bytes())
    result = extract_evidence(source, tmp_path / "valid", 0, .3)
    assert result["status"] == "completed"
    assert result["source"]["demuxer"] == "mov"


def test_webm_is_a_supported_self_contained_source(tmp_path):
    source = tmp_path / "source.webm"
    ffmpeg("-f", "lavfi", "-i", "color=blue:size=64x48:rate=10:duration=1",
           "-c:v", "libvpx", source)
    result = extract_evidence(source, tmp_path / "webm", 0, .3)
    assert result["status"] == "completed"
    assert result["source"]["demuxer"] == "matroska"
