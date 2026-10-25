"""Small playback derivatives of verified inspection clips, never inference inputs."""
import argparse
import json
from pathlib import Path
import math
import re
import shutil
import subprocess
import tempfile

from imageio_ffmpeg import get_ffmpeg_exe

from .prepare_video import sha256_file
from .video_evidence import _source_media


def playback_copy(source, target, *, expected_sha256, duration_seconds, has_audio):
    """Keep the whole selected interval and audio; resize only for web playback.

    The inference source remains unchanged. The returned hashes identify both
    files so the UI cannot mistake its lighter playback file for model input.
    """
    source, target = Path(source).resolve(), Path(target)
    if target.exists() or target.is_symlink():
        raise ValueError('Playback target already exists.')
    if (not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)
            or sha256_file(source) != expected_sha256):
        raise ValueError('Inspection source hash mismatch.')
    if (type(duration_seconds) not in {int, float} or not math.isfinite(duration_seconds)
            or not 0 < duration_seconds <= 301 or type(has_audio) is not bool):
        raise ValueError('Invalid playback interval or audio flag.')
    ffmpeg = get_ffmpeg_exe()
    original, safe_inputs = _source_media(ffmpeg, source)
    if abs(original['duration_seconds'] - duration_seconds) > .06 or original['has_audio'] != has_audio:
        raise ValueError('Inspection source duration or audio mismatch.')
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-n',
                    *safe_inputs,
                    '-map', '0:v:0', '-map', '0:a:0?', '-vf', "scale='min(640,iw)':-2",
                    '-c:v', 'libx264', '-crf', '25', '-preset', 'fast', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', str(target)],
                   capture_output=True, check=True, timeout=240)
    encoded, _ = _source_media(ffmpeg, target)
    encoded.pop("demuxer", None)
    if sha256_file(source) != expected_sha256:
        raise ValueError("Inspection source changed during playback encoding.")
    if (abs(encoded['duration_seconds'] - duration_seconds) > .1
            or encoded['has_audio'] != has_audio or target.stat().st_size > 40 * 1024 * 1024):
        raise ValueError('Playback derivative exceeds duration, audio or size bounds.')
    return {'sha256': sha256_file(target), 'source_sha256': expected_sha256,
            'size_bytes': target.stat().st_size, **encoded,
            'derivative': 'Web playback copy, H.264 up to 640 pixels wide; original audio retained as AAC. Model inspected the separately hashed source clip.'}


def export_playback_inspection(input_path, out, public_base, *, reviewed=False):
    """Add playable clips to a v1 export without rewriting the saved analysis."""
    from .export_case_inspection import export_inspection, no_private_text
    input_path, out = Path(input_path).resolve(), Path(out)
    if out.exists() or out.is_symlink():
        raise ValueError('Publication destination already exists.')
    with tempfile.TemporaryDirectory(prefix='argon-playback-') as temporary:
        stage = Path(temporary) / 'public'
        result = export_inspection(input_path, stage, public_base, reviewed=reviewed)
        for clip in result['clips']:
            source_record = input_path.parent / clip['id'] / 'source.json'
            if not source_record.is_file():
                source_record = input_path.parent / 'prior-run' / clip['id'] / 'source.json'
            source = json.loads(source_record.read_text())
            excerpt = clip['source_excerpt']
            if source['sha256'] != excerpt['sha256']:
                raise ValueError('Playback source record does not match inspection.')
            name = clip['id'] + '.mp4'
            media = playback_copy(source['video'], stage / 'media' / name,
                expected_sha256=excerpt['sha256'], duration_seconds=excerpt['duration_seconds'],
                has_audio=excerpt['has_audio'])
            media['video_href'] = f'{public_base}/media/{name}'
            clip['media'] = {'clip': media, 'previews': []}
        no_private_text(result)
        (stage / 'analysis.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        shutil.copytree(stage, out)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--public-base', required=True)
    parser.add_argument('--reviewed', action='store_true')
    args = parser.parse_args()
    value = export_playback_inspection(args.input, args.out, args.public_base, reviewed=args.reviewed)
    print(json.dumps({'clips': len(value['clips']), 'status': value['status']}))
