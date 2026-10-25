"""Actual FFmpeg extraction: source seek clocks, pixels, audio, and bounds."""
import subprocess

import pytest
from imageio_ffmpeg import get_ffmpeg_exe

from scripts import hosted_media as media
from scripts.prepare_video import inspect_media


def ffmpeg(*args):
    subprocess.run([get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error', '-nostdin', '-n', *map(str, args)],
                   check=True, capture_output=True)


@pytest.fixture
def source(tmp_path):
    path = tmp_path/'source.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'testsrc=size=96x64:rate=10:duration=4',
           '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4',
           '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p', '-c:a', 'aac', '-shortest', path)
    return path


def pixels(path):
    return subprocess.check_output([get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error', '-nostdin',
                                   '-i', str(path), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'])


def test_seek_preserves_actual_source_clock_and_audio(source, tmp_path):
    clip = tmp_path/'clip.mp4'
    result = media.clip(source, clip, 1.21, 2.8)
    assert result['first_decoded_source_seconds'] == 1.3
    assert result['last_decoded_source_seconds'] == 2.7
    assert inspect_media(get_ffmpeg_exe(), clip)['has_audio']
    frame = tmp_path/'frame.png'
    result = media.frame(source, frame, 1.21, 2.8)
    assert result['source_seconds'] == 1.3
    assert result['requested_source_seconds'] == 1.21
    crop = tmp_path/'crop.png'
    box = media.crop(frame, crop, [0, 0, 500, 500])
    assert box['pixel_xyxy'] == [0, 0, 48, 32]
    raw = pixels(frame)
    expected = b''.join(raw[(y*96)*3:(y*96+48)*3] for y in range(32))
    assert pixels(crop) == expected


def test_manifest_disguised_as_video_is_rejected(tmp_path):
    fake = tmp_path/'video.mp4'
    fake.write_text('ffconcat version 1.0\nfile /etc/passwd\n')
    with pytest.raises(ValueError):
        media.validate_source(fake)


def test_exclusive_boundary_and_no_overwrite(source, tmp_path):
    with pytest.raises(ValueError):
        media.frame(source, tmp_path/'none.png', 1.21, 1.3)
    old = tmp_path/'old.png'
    old.write_bytes(b'keep')
    with pytest.raises(ValueError):
        media.frame(source, old, 1.21, 2.8)
    assert old.read_bytes() == b'keep'


@pytest.mark.parametrize('bounds', [(-1, 1), (0, 301), (2, 1), (float('nan'), 2)])
def test_invalid_clip_bounds(source, tmp_path, bounds):
    with pytest.raises(ValueError):
        media.clip(source, tmp_path/'bad.mp4', *bounds)


def test_resolution_cap_before_extraction(tmp_path):
    source = tmp_path/'large.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'color=size=2048x1080:duration=0.1', '-c:v', 'libx264', source)
    with pytest.raises(ValueError, match='1920'):
        media.validate_source(source)


def test_truncated_encoded_clip_rejected(source, tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'inspect_media', lambda *_: {'duration_seconds':.2,'has_audio':True})
    with pytest.raises(ValueError,match='truncation'):
        media.clip(source,tmp_path/'clip.mp4',1.,2.)


def test_missing_audio_rejected(source, tmp_path, monkeypatch):
    monkeypatch.setattr(media, 'inspect_media', lambda *_: {'duration_seconds':1.,'has_audio':False})
    with pytest.raises(ValueError,match='audio'):
        media.clip(source,tmp_path/'clip.mp4',1.,2.)


def test_surround_audio_layout_survives_clip_filters(tmp_path):
    source = tmp_path/'surround.mp4'
    tones = '|'.join(f'0.1*sin(2*PI*{frequency}*t)' for frequency in (200, 300, 400, 60, 500, 600))
    ffmpeg('-f', 'lavfi', '-i', 'testsrc=size=96x64:rate=10:duration=4',
           '-f', 'lavfi', '-i', f'aevalsrc={tones}:s=48000:d=4:c=5.1',
           '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
           '-channel_layout:a', '5.1', '-shortest', source)
    assert media.validate_source(source)['audio_layout'] == '5.1'
    target = tmp_path/'clip.mp4'
    result = media.clip(source, target, 1., 3.)
    assert result['audio_layout'] == '5.1'
    assert media.validate_source(target)['audio_layout'] == '5.1'
    assert result['encoded_duration_seconds'] == pytest.approx(2., abs=.05)
    assert result['first_decoded_source_seconds'] == 1.
    assert result['last_decoded_source_seconds'] == 2.9
