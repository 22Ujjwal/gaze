import subprocess

import pytest
from imageio_ffmpeg import get_ffmpeg_exe

from scripts.prepare_video import sha256_file
from scripts.publication_media import playback_copy


@pytest.fixture
def av_source(tmp_path):
    path = tmp_path / 'source.mp4'
    subprocess.run([get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error', '-n',
        '-f', 'lavfi', '-i', 'testsrc=size=96x64:rate=10:duration=1',
        '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(path)],
        check=True, capture_output=True)
    return path


def test_playback_preserves_audio_duration_and_original_bytes(av_source, tmp_path):
    digest = sha256_file(av_source)
    output = tmp_path / 'public/clip.mp4'
    result = playback_copy(av_source, output, expected_sha256=digest, duration_seconds=1, has_audio=True)
    assert result['has_audio'] is True
    assert abs(result['duration_seconds']-1) < .1
    assert result['source_sha256'] == sha256_file(av_source) == digest
    assert result['sha256'] == sha256_file(output)
    assert 'path' not in result
    with pytest.raises(ValueError, match='already exists'):
        playback_copy(av_source, output, expected_sha256=digest, duration_seconds=1, has_audio=True)


@pytest.mark.parametrize('changes', [
    {'expected_sha256': '0'*64}, {'duration_seconds': 30}, {'has_audio': False},
    {'duration_seconds': float('nan')}, {'duration_seconds': True}])
def test_wrong_source_metadata_never_creates_public_file(av_source, tmp_path, changes):
    kwargs = {'expected_sha256': sha256_file(av_source), 'duration_seconds': 1, 'has_audio': True, **changes}
    output = tmp_path / 'out.mp4'
    with pytest.raises(ValueError):
        playback_copy(av_source, output, **kwargs)
    assert not output.exists()


def test_hash_valid_playlist_disguised_as_mp4_is_rejected_before_decoding(av_source,tmp_path):
    manifest=tmp_path/'renamed.mp4'
    manifest.write_text(f'ffconcat version 1.0\nfile {av_source}\n')
    out=tmp_path/'public/clip.mp4'
    with pytest.raises(ValueError,match='self-contained'):
        playback_copy(manifest,out,expected_sha256=sha256_file(manifest),duration_seconds=1,has_audio=True)
    assert not out.exists()
