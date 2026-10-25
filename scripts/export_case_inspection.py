#!/usr/bin/env python3
"""Publish one explicitly reviewed inspection and verified PNG evidence.

This is an allowlist export, not a directory copy. Review must cover the model
text, exact prompts and actual pixels. A flag records that decision; it does not
perform a privacy or clinical review. No source video or provider trace is copied.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import subprocess
from urllib.parse import urlsplit

from imageio_ffmpeg import get_ffmpeg_exe

try:
    from . import case_inspection as case
except ImportError:
    import case_inspection as case

USAGE_KEYS = ('total_tokens', 'input_tokens', 'output_tokens', 'total_token_count',
              'prompt_token_count', 'candidates_token_count', 'thoughts_token_count',
              'cached_content_token_count', 'tool_use_prompt_token_count', 'total_cached_tokens', 'total_thought_tokens',
              'total_input_tokens', 'total_output_tokens', 'total_tool_use_tokens')
MODALITY_KEYS = {'input_tokens_by_modality': 'tokens', 'output_tokens_by_modality': 'tokens',
                 'tool_use_tokens_by_modality': 'tokens', 'prompt_tokens_details': 'token_count',
                 'candidates_tokens_details': 'token_count', 'cache_tokens_details': 'token_count',
                 'tool_use_prompt_tokens_details': 'token_count'}
PRIVATE_TEXT = re.compile(r'(?:/(?:Users|home|var|tmp|private)/|[A-Za-z]:\\|(?:file|gs|s3)://|'
                          r'generativelanguage\.googleapis\.com|\b(?:files|interactions)/[A-Za-z0-9_-]+|\bAIza[A-Za-z0-9_-]+)')
CLIP_KEY_RECOVERY = 'exact_clip_observations_key_recovery_v1'
CLIP_KEY_REPAIR = {'path': '$[" observations"]', 'raw_value': ' observations', 'normalized_value': 'observations'}


def pick(value, keys):
    return {key: value[key] for key in keys if key in value}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def usage(value):
    if not isinstance(value, dict):
        return None
    output = {key: value[key] for key in USAGE_KEYS if key in value and
              (value[key] is None or (type(value[key]) is int and value[key] >= 0))}
    for key, counter in MODALITY_KEYS.items():
        rows = value.get(key)
        if isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get('modality'), str)
                and re.fullmatch(r'[A-Za-z_]{1,32}', row['modality'])
                and type(row.get(counter)) is int and row[counter] >= 0 for row in rows):
            output[key] = [pick(row, ('modality', counter)) for row in rows]
    return output


def public_recovery(value):
    if not isinstance(value, dict):
        return None
    output = pick(value, ('protocol', 'original_run_sha256', 'original_artifact_tree_sha256', 'original_status',
        'module_sha256', 'repair_scope', 'prior_generation_requests', 'prior_reported_tokens', 'max_new_generation_requests',
        'new_generation_requests', 'new_reported_tokens', 'new_usage_complete', 'elapsed_seconds'))
    output['format_repairs'] = [{'field': row['path'], **pick(row, ('raw_value', 'numeric_value', 'normalized_value'))} for row in value.get('format_repairs', [])]
    return output


def contained(root, relative):
    path = (root / relative).resolve()
    require(path.is_relative_to(root.resolve()), 'Artifact path escapes its expected directory.')
    return path


def verified_prior_run(root, recovery):
    if not recovery:
        return None
    require(recovery.get('protocol') in {'canonical_box_integer_recovery_v1', CLIP_KEY_RECOVERY}, 'Unsupported recovery artifact layout.')
    if recovery['protocol'] == CLIP_KEY_RECOVERY:
        require(recovery.get('format_repairs') == [CLIP_KEY_REPAIR], 'Unsupported clip-key recovery repair.')
    prior = contained(root, 'prior-run')
    inventory = read(contained(root, 'replayed-artifacts.json'))
    tree_hash = hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()
    require(tree_hash == recovery['original_artifact_tree_sha256'], 'Original artifact inventory hash mismatch.')
    actual = {str(path.relative_to(prior)) for path in prior.rglob('*') if path.is_file()}
    require(actual == set(inventory), 'Original artifact tree has missing or unexpected files.')
    for relative, digest in inventory.items():
        path = contained(prior, relative)
        require(case.sha256_file(path) == digest, 'Preserved original artifact bytes changed.')
    original = contained(prior, 'case-analysis.json')
    require(case.sha256_file(original) == recovery['original_run_sha256'] and read(original)['status'] == 'incomplete',
            'Original incomplete run does not match recovery provenance.')
    return prior


def verify_clip_key_recovery(root, prior, data):
    if data.get('recovery', {}).get('protocol') != CLIP_KEY_RECOVERY:
        return
    require(len(data['clips']) == 1 and re.fullmatch(r'clip-[0-9]{3}', data['clips'][0]['id']),
            'Clip-key recovery requires one declared clip.')
    clip = data['clips'][0]
    raw = contained(prior, f"{clip['id']}/video/analysis.md").read_text()
    normalized, repairs = case.repair_clip_observations_key(raw, clip['source_excerpt']['duration_seconds'])
    require(repairs == [CLIP_KEY_REPAIR]
            and contained(root, f"{clip['id']}/video/analysis.original.md").read_text() == raw
            and contained(root, f"{clip['id']}/video/analysis.md").read_text() == normalized,
            'Recovered video text differs from the exact saved key-only repair.')
    stages = clip['stages']
    video = [stage for stage in stages if stage['role'] == 'video']
    require(len(video) == 1 and video[0].get('origin') == 'saved_response_replay'
            and video[0].get('original_validation_status') == 'failed'
            and video[0].get('format_repairs') == [CLIP_KEY_REPAIR]
            and all(stage.get('origin') == 'new_provider_request' for stage in stages if stage['role'] != 'video'),
            'Clip-key recovery stage origins or repair record changed.')


def artifact_root(root, prior, clip, role):
    if prior is None:
        return root
    stages = [stage for stage in clip['stages'] if stage['role'] == role]
    require(len(stages) == 1, 'Recovery needs one declared stage origin per role.')
    origin = stages[0].get('origin')
    require(origin in {'saved_response_replay', 'new_provider_request'}, 'Unknown recovery stage origin.')
    return prior if origin == 'saved_response_replay' else root


def no_private_text(value):
    if isinstance(value, dict):
        for child in value.values():
            no_private_text(child)
    elif isinstance(value, list):
        for child in value:
            no_private_text(child)
    elif isinstance(value, str):
        require(not PRIVATE_TEXT.search(value), 'Export contains a local path, provider resource or credential-shaped text; review before publishing.')


def same_time(left, right):
    return all(type(v) in {int, float} and math.isfinite(v) for v in (left, right)) and abs(left-right) < 1e-6


def source_offset(clip):
    """Keep the measured excerpt anchor distinct from the requested cut time."""
    start = clip['source_interval']['start_seconds']
    offset = clip['source_excerpt'].get('source_offset_seconds', start)
    require(all(type(value) in {int, float} and math.isfinite(value) for value in (start, offset))
            and abs(offset-start) <= .001, 'Measured source offset exceeds the acquisition clock tolerance.')
    return offset


def png_bytes(path, expected_sha, width, height):
    require(path.suffix.lower() == '.png', 'Only PNG evidence may be exported.')
    require(path.stat().st_size <= 32 * 1024 * 1024, 'Evidence PNG exceeds the export size bound.')
    content = path.read_bytes()
    require(hashlib.sha256(content).hexdigest() == expected_sha, 'Evidence PNG SHA-256 mismatch.')
    require(len(content) >= 33 and content[:8] == b'\x89PNG\r\n\x1a\n' and content[12:16] == b'IHDR'
            and struct.unpack('>II', content[16:24]) == (width, height), 'Evidence image format or dimensions mismatch.')
    decoded = subprocess.run([get_ffmpeg_exe(), '-hide_banner', '-loglevel', 'error', '-xerror',
        '-f', 'image2pipe', '-c:v', 'png', '-i', 'pipe:0', '-frames:v', '1', '-f', 'null', '-'],
        input=content, capture_output=True, timeout=20)
    require(decoded.returncode == 0, 'Evidence PNG cannot be decoded.')
    return content


def image_asset(root, clip, frame, crop=None):
    """Validate extractor provenance; absence stays absent, mismatches fail closed."""
    directory = contained(root, f"{clip['id']}/" + ('crop-evidence' if crop else f"frame-{frame['frame_index']:02d}"))
    manifest_path = contained(directory, 'manifest.json')
    if not manifest_path.exists():
        return None
    manifest = read(manifest_path)
    require(manifest.get('status') == 'completed' and manifest.get('source', {}).get('sha256') == clip['source_excerpt']['sha256'],
            'Extractor manifest is incomplete or refers to another source.')
    require(len(manifest.get('frames', [])) == 1, 'Expected one exact extracted parent frame.')
    parent = manifest['frames'][0]
    require(parent['sha256'] == frame['sha256'] and same_time(parent['decoded_source_seconds'], frame['decoded_clip_seconds'])
            and same_time(frame['decoded_source_seconds'], source_offset(clip) + parent['decoded_source_seconds'])
            and parent['width'] == frame['width'] and parent['height'] == frame['height'], 'Frame identity, dimensions or source clock mismatch.')
    item = parent
    if crop is not None:
        require(len(manifest.get('crops', [])) == 1, 'Expected one exact extracted crop.')
        item = manifest['crops'][0]
        require(item['parent_frame_sha256'] == frame['sha256'] and item['sha256'] == crop['sha256']
                and item['box_2d'] == crop['box_2d'] and item['pixel_xyxy'] == crop['pixel_xyxy']
                and same_time(item['decoded_source_seconds'], frame['decoded_clip_seconds'])
                and same_time(crop['source_seconds'], frame['decoded_source_seconds']), 'Crop parent, bounds, SHA or source clock mismatch.')
    path = contained(directory, item['path'])
    if not path.exists():
        return None
    return png_bytes(path, item['sha256'], item['width'], item['height'])


def stage_export(root, clip, stage, plan, clip_index):
    role = stage['role']
    require(role in {'video', 'frames', 'crop'}, 'Unknown inspection stage.')
    output = pick(stage, ('role', 'status', 'model_requested', 'model_returned', 'reported_tokens',
                         'recording_errors', 'elapsed_seconds', 'navigation_calls', 'navigation_results', 'origin', 'original_validation_status'))
    if stage.get('format_repairs'):
        output['format_repairs'] = [{'field': row['path'], **pick(row, ('raw_value', 'numeric_value', 'normalized_value'))} for row in stage['format_repairs']]
    output['usage'] = usage(stage.get('usage'))
    output['error'] = pick(stage['error'], ('class', 'status')) if stage.get('error') else None
    if 'cleanup' in stage:
        output['cleanup'] = pick(stage['cleanup'], ('file_delete_api_accepted', 'interaction_delete_api_accepted', 'erasure_independently_verified'))
    output['prompt'] = None
    if stage['status'] == 'not_started':
        return output
    directory = {'video': 'video', 'frames': 'frames-model', 'crop': 'crop-model'}[role]
    path = contained(root, f"{clip['id']}/{directory}/prompt.txt")
    require(path.is_file(), 'An attempted stage is missing its exact prompt.')
    text = path.read_text()
    expected = (plan['prompt_sha256']['video'][clip_index] if role == 'video' else
                plan['prompt_sha256']['frames'][str(len(clip['frame_checks']))] if role == 'frames' else plan['prompt_sha256']['crop'])
    require(hashlib.sha256(text.encode()).hexdigest() == expected, 'Saved stage prompt differs from the frozen plan.')
    output.update(prompt=text, prompt_sha256=expected)
    return output


def export_inspection(input_path, out, public_base, *, reviewed=False):
    require(reviewed is True, 'Explicit --reviewed is required for publication.')
    input_path, out = Path(input_path).resolve(), Path(out).absolute()
    require(not out.exists() and not out.is_symlink(), 'Destination already exists; exports never overwrite.')
    require(isinstance(public_base, str) and re.fullmatch(r'/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*', public_base), 'Use a root-relative public directory without traversal or query parameters.')
    raw = input_path.read_bytes()
    data, root = json.loads(raw), input_path.parent
    require(data.get('schema_version') == 1 and data.get('kind') == 'case_video_inspection' and data.get('status') == 'completed'
            and data.get('run', {}).get('scored') is False, 'Only completed, unscored case inspections may be exported.')
    prior = verified_prior_run(root, data.get('recovery'))
    verify_clip_key_recovery(root, prior, data)
    source_url = urlsplit(data['source']['url'])
    require(source_url.scheme == 'https' and source_url.hostname and not source_url.username and not source_url.password, 'Source URL must be a public HTTPS page.')
    plan = data['plan']
    output = pick(data, ('schema_version', 'kind', 'status', 'limitations'))
    output.update(publication_reviewed=True, source=pick(data['source'], ('url', 'case_id', 'index_sha256')),
                  publication={'source_analysis_sha256': hashlib.sha256(raw).hexdigest(), 'review_scope': 'Model text, exact prompts and selected source pixels reviewed for public sharing.'})
    if data.get('recovery'):
        output['recovery'] = public_recovery(data['recovery'])
    output['plan'] = pick(plan, ('indexed_screen_seconds', 'selection_rule', 'module_sha256', 'prompt_exclusions'))
    output['plan']['source_intervals'] = [pick(row, ('id', 'start_seconds', 'end_seconds')) for row in plan['source_intervals']]
    output['plan']['budget'] = pick(plan['budget'], ('video_calls', 'max_frame_calls', 'max_crop_calls', 'max_generation_requests', 'video_output_tokens', 'image_output_tokens', 'automatic_retries', 'image_automatic_continuation'))
    output['plan']['first_pass_usage_separate'] = usage(plan.get('first_pass_usage_separate'))
    output['plan']['first_pass_prior_attempts_separate'] = [{**pick(row, ('status', 'elapsed_seconds')), 'usage': usage(row.get('usage'))} for row in plan.get('first_pass_prior_attempts_separate') or []]
    output['run'] = pick(data['run'], ('model_requested', 'scored', 'generation_slots_started', 'reported_tokens', 'usage_complete', 'elapsed_seconds', 'started_at_utc', 'finished_at_utc', 'cost_usd', 'cost_note'))
    assets, output['clips'] = {}, []
    require(0 < len(data['clips']) <= case.MAX_CLIPS and len({row['id'] for row in data['clips']}) == len(data['clips']), 'Invalid clip count or duplicate clip ID.')
    for clip_index, clip in enumerate(data['clips']):
        require(re.fullmatch(r'clip-[0-9]{3}', clip['id']) and clip['status'] == 'completed', 'Invalid or incomplete clip.')
        source_offset(clip)
        result = pick(clip, ('id', 'status', 'continuity_limits', 'crop_status'))
        result['source_interval'] = pick(clip['source_interval'], ('id', 'start_seconds', 'end_seconds'))
        result['source_excerpt'] = pick(clip['source_excerpt'], ('sha256', 'manifest_sha256', 'duration_seconds', 'source_offset_seconds', 'has_audio', 'derivative'))
        result['observations'] = []
        for row in clip['observations']:
            observation = case.Observation.model_validate(pick(row, case.Observation.model_fields)).model_dump(mode='json')
            observation.update(pick(row, ('source_start_seconds', 'source_end_seconds', 'time_basis')))
            result['observations'].append(observation)
        result['frame_checks'] = []
        require(len(clip['frame_checks']) <= 2 and [row['frame_index'] for row in clip['frame_checks']] == list(range(len(clip['frame_checks']))), 'Invalid frame count or ordering.')
        for frame in clip['frame_checks']:
            row = pick(frame, ('frame_index', 'requested_source_seconds', 'decoded_clip_seconds', 'decoded_source_seconds', 'sha256', 'width', 'height', 'verification_status'))
            row['video_proposal'] = case.Keyframe.model_validate(frame['video_proposal']).model_dump(mode='json')
            row['image_observation'] = case.FrameObservation.model_validate(frame['image_observation']).model_dump(mode='json') if frame.get('image_observation') else None
            name = f"{clip['id']}-frame-{frame['frame_index']:02d}.png"
            content = image_asset(artifact_root(root, prior, clip, 'frames'), clip, frame)
            row.update(image_href=f'{public_base}/images/{name}' if content is not None else None, image_status='verified' if content is not None else 'not_available')
            if content is not None:
                assets[name] = content
            result['frame_checks'].append(row)
        crop = clip.get('crop_analysis')
        result['crop_analysis'] = None
        if crop is not None:
            require(type(crop['frame_index']) is int and 0 <= crop['frame_index'] < len(clip['frame_checks']), 'Invalid crop parent index.')
            row = pick(crop, ('frame_index', 'source_seconds', 'box_2d', 'pixel_xyxy', 'sha256'))
            row['observation'] = case.CropAnalysis.model_validate(crop['observation']).model_dump(mode='json')
            content = image_asset(artifact_root(root, prior, clip, 'crop'), clip, clip['frame_checks'][crop['frame_index']], crop)
            name = f"{clip['id']}-crop.png"
            row.update(image_href=f'{public_base}/images/{name}' if content is not None else None, image_status='verified' if content is not None else 'not_available')
            if content is not None:
                assets[name] = content
            result['crop_analysis'] = row
        result['stages'] = [stage_export(artifact_root(root, prior, clip, stage['role']), clip, stage, plan, clip_index) for stage in clip['stages']]
        output['clips'].append(result)
    no_private_text(output)
    serialized = json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    # Validate everything before creating public output. Bytes copied below are
    # the same in-memory PNG bytes that were hashed, not a second unchecked read.
    out.mkdir(parents=True, exist_ok=False)
    if assets:
        (out / 'images').mkdir()
        for name, content in assets.items():
            (out / 'images' / name).write_bytes(content)
    (out / 'analysis.json').write_text(serialized)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--public-base', required=True)
    parser.add_argument('--reviewed', action='store_true')
    args = parser.parse_args()
    result = export_inspection(args.input, args.out, args.public_base, reviewed=args.reviewed)
    print(json.dumps({'status': result['status'], 'clips': len(result['clips']), 'publication_reviewed': True}))


if __name__ == '__main__':
    main()
