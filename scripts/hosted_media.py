"""Bounded, dependency-free source extraction for short hosted requests.

Seek before decoding while retaining input timestamps; no resizing or generated
pixels. Each operation has a 75-second subprocess budget and a 100 MiB output
cap. The recording itself stays in private Blob between requests.
"""
from __future__ import annotations

import math
import re
import subprocess

from imageio_ffmpeg import get_ffmpeg_exe

from scripts.prepare_video import sha256_file, inspect_media
from scripts.video_evidence import _source_media, _decoded_frames, _png_size

MAX_BYTES = 100 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 1920 * 1080
TIMEOUT = 75


def validate_source(path):
    ffmpeg = get_ffmpeg_exe()
    media, inputs = _source_media(ffmpeg, path)
    result = subprocess.run([ffmpeg, '-hide_banner', '-nostdin', *inputs], capture_output=True,
                            text=True, timeout=20)
    sizes = re.findall(r'Video:.*?\b(\d{2,5})x(\d{2,5})\b', result.stderr)
    if not sizes or any(int(w) * int(h) > MAX_PIXELS for w, h in sizes):
        raise ValueError('Hosted extraction requires video no larger than 1920×1080 pixels in area.')
    # AAC can lose its named channel layout through atrim/asetpts in the bundled
    # FFmpeg. Carry the probed layout to the encoder rather than downmixing or
    # guessing positions from a channel count. Only the mapped first audio stream
    # matters; arbitrary metadata is never used as a command-line option.
    audio = re.search(r'Stream .*?Audio:.*?\b\d+ Hz,\s*([^,\n]+)', result.stderr)
    layout = audio.group(1).strip() if audio else None
    if layout and re.fullmatch(r'(?:mono|stereo|[1-9]\.\d(?:\([a-z]+\))?)', layout):
        media['audio_layout'] = layout
    return media


def run(args):
    result = subprocess.run([get_ffmpeg_exe(), '-hide_banner', '-nostdin', '-n', *args],
                            capture_output=True, text=True, timeout=TIMEOUT)
    if result.returncode:
        raise ValueError('Source extraction failed.')
    return result.stderr


def descriptor(path, **fields):
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('Derived media exceeds the hosted size limit.')
    return {'size_bytes': path.stat().st_size, 'sha256': sha256_file(path), **fields}


def clip(source, target, start, end):
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (start, end)) or not 0 <= start < end or end-start > 300:
        raise ValueError('Clip bounds are invalid.')
    ffmpeg = get_ffmpeg_exe()
    media, inputs = _source_media(ffmpeg, source)
    validated = validate_source(source)
    layout = validated.get('audio_layout')
    audio_options = ['-channel_layout:a', layout] if layout else []
    channel_parts = re.match(r'(\d)\.(\d)', layout or '')
    channels = sum(map(int, channel_parts.groups())) if channel_parts else 2
    audio_bitrate = f'{max(128, 64 * channels)}k'
    if end > media['duration_seconds']:
        raise ValueError('Clip exceeds source bounds.')
    # Input seeking limits decoding; copyts preserves the measured source clock.
    inputs = [*inputs[:-2], '-ss', str(start), '-i', str(source)]
    log = run(['-copyts', *inputs, '-map', '0:v:0', '-map', '0:a:0?',
               '-vf', f'trim=start={start}:end={end},showinfo,setpts=PTS-{start}/TB',
               '-af', f'atrim=start={start}:end={end},asetpts=PTS-{start}/TB',
               '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
               '-c:a', 'aac', '-b:a', audio_bitrate, *audio_options, '-fps_mode', 'vfr', '-t', str(end-start),
               '-fs', str(MAX_BYTES+1), '-movflags', '+faststart', str(target)])
    frames = _decoded_frames(log)
    if any(not start-0.001 <= row['decoded_source_seconds'] < end for row in frames):
        raise ValueError('Extracted clip lost its source timestamp bounds.')
    encoded = inspect_media(ffmpeg, target)
    if abs(encoded['duration_seconds']-(end-start)) > 0.25:
        raise ValueError('Encoded clip duration indicates truncation or an unsupported timing gap.')
    if media['has_audio'] and not encoded['has_audio']:
        raise ValueError('Source audio was lost during clip extraction.')
    if layout and validate_source(target).get('audio_layout') != layout:
        raise ValueError('Source audio channel layout changed during clip extraction.')
    return descriptor(target, mime_type='video/mp4', encoded_duration_seconds=encoded['duration_seconds'],
                      has_audio=encoded['has_audio'], audio_layout=layout, source_start_seconds=start,
                      source_end_seconds=end, first_decoded_source_seconds=frames[0]['decoded_source_seconds'],
                      last_decoded_source_seconds=frames[-1]['decoded_source_seconds'],
                      clock_note='Source seek with retained timestamps; derived video is re-encoded. Source time is not elapsed care time.')


def frame(source, target, seconds, end):
    if not 0 <= seconds < end:
        raise ValueError('Frame time outside source bounds.')
    _, inputs = _source_media(get_ffmpeg_exe(), source)
    inputs = [*inputs[:-2], '-ss', str(seconds), '-i', str(source)]
    log = run(['-copyts', *inputs, '-map', '0:v:0', '-vf',
               f"select='gte(t,{seconds})*lt(t,{end})',format=rgb24,showinfo",
               '-frames:v', '1', '-fps_mode', 'passthrough', '-an', str(target)])
    row = _decoded_frames(log)[0]
    if not seconds <= row['decoded_source_seconds'] < end or _png_size(target) != (row['width'], row['height']):
        raise ValueError('Frame timestamp or pixel dimensions did not match the decoder.')
    if row['width'] * row['height'] > MAX_PIXELS or target.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError('Source frame exceeds the hosted pixel or PNG byte limit.')
    return descriptor(target, mime_type='image/png', requested_source_seconds=seconds,
                      source_seconds=row['decoded_source_seconds'], width=row['width'], height=row['height'])


def crop(source, target, box):
    if len(box) != 4 or any(type(n) not in (float, int) or not math.isfinite(n) or not 0 <= n <= 1000 for n in box):
        raise ValueError('Invalid crop coordinates.')
    ymin, xmin, ymax, xmax = box
    if ymin >= ymax or xmin >= xmax:
        raise ValueError('Crop has no positive area.')
    width, height = _png_size(source)
    if width*height > MAX_PIXELS or source.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError('Crop source exceeds hosted bounds.')
    left, top = math.floor(xmin*width/1000), math.floor(ymin*height/1000)
    right, bottom = math.ceil(xmax*width/1000), math.ceil(ymax*height/1000)
    run(['-i', str(source), '-vf', f'crop={right-left}:{bottom-top}:{left}:{top}:exact=1,format=rgb24',
         '-frames:v', '1', str(target)])
    if _png_size(target) != (right-left, bottom-top):
        raise ValueError('Crop dimensions differ from the requested pixels.')
    return descriptor(target, mime_type='image/png', width=right-left, height=bottom-top,
                      box_2d=box, pixel_xyxy=[left, top, right, bottom], parent_sha256=sha256_file(source))
