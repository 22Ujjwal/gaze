"""Publish a reviewed parallel inspection with verified clips, GIFs and pixels."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import tempfile
from urllib.parse import urlsplit

from . import case_inspection as case, parallel_inspection as parallel
from .export_case_inspection import (
    contained, no_private_text, pick as raw_pick, png_bytes, read, require, same_time, usage,
)
from .prepare_video import sha256_file
from .publication_media import playback_copy


# Keys alone are not a publication boundary: every exported value has a type.
_STRINGS = set("kind status crop_status url case_id index_sha256 protocol module_sha256 selection_rule crop_selection id sha256 manifest_sha256 derivative time_basis verification_status stage_id role model_requested model_returned started_at_utc finished_at_utc cost_note video_thinking image_thinking image_media_resolution thinking media_resolution path raw_value source_sha256 parent_frame_sha256 class case_inspection.py video_evidence.py".split())
_INTS = set("schema_version max_frames_per_clip max_crops_per_clip clip_workers max_concurrent_provider_calls video_calls max_frame_calls max_crop_calls max_generation_requests video_output_tokens image_output_tokens generation_slots_started reported_tokens provider_calls_in_flight peak_provider_calls_in_flight frame_index width height recording_errors navigation_calls navigation_results numeric_value size_bytes fps max_output_tokens attempts".split())
_NUMBERS = set("indexed_screen_seconds start_seconds end_seconds duration_seconds source_offset_seconds source_start_seconds source_end_seconds requested_source_seconds decoded_clip_seconds decoded_source_seconds source_seconds decoded_first_seconds decoded_last_seconds elapsed_seconds cost_usd".split())
_BOOLS = set("automatic_retries image_automatic_continuation scored usage_complete has_audio muted automatic_continuation".split())
_STRING_LISTS = {'limitations', 'event_ids', 'prompt_exclusions', 'continuity_limits'}
_NUMBER_LISTS = {'box_2d', 'pixel_xyxy'}


def pick(value, keys):
    require(isinstance(value, dict), 'Expected public metadata object.')
    output = {}
    for key in keys:
        if key not in value:
            continue
        item = value[key]
        if item is None:
            output[key] = None
            continue
        if key in _STRINGS:
            valid = type(item) is str
        elif key in _INTS:
            valid = type(item) is int and item >= 0
        elif key in _NUMBERS:
            valid = type(item) in {float, int} and math.isfinite(item) and item >= 0
        elif key in _BOOLS:
            valid = type(item) is bool
        elif key in _STRING_LISTS:
            valid = type(item) is list and all(type(v) is str for v in item)
        elif key in _NUMBER_LISTS:
            valid = (type(item) is list and len(item) == 4
                     and all(type(v) in {int, float} and math.isfinite(v) and v >= 0 for v in item))
        else:
            raise ValueError(f'No public type contract for {key}.')
        require(valid, f'Invalid public metadata type: {key}.')
        output[key] = item
    return output


def sanitized_error(value):
    require(isinstance(value, dict) and type(value.get('class')) is str, 'Invalid error record.')
    status = value.get('status')
    require(status is None or type(status) is int, 'Invalid error status.')
    return {'class': value['class'], 'status': status}


def public_source(value):
    result = pick(value, ('url', 'case_id', 'index_sha256'))
    url = urlsplit(result['url'])
    require(url.scheme == 'https' and url.hostname and not url.username and not url.password and not url.fragment,
            'Source URL must be public HTTPS without credentials.')
    if url.query:
        from .agentic_video import canonical_youtube_url
        require(canonical_youtube_url(result['url'])[0] == result['url'], 'Source query is not a canonical public video ID.')
    return result


def trace_complete(raw, role):
    count = raw.get('recording_errors')
    return (type(count) is int and count == 0
            and (role != 'video' or raw.get('interaction_recording_errors') == []))


def verified_image(root, clip, frame, crop=None):
    """Cross-check bytes against the extractor, parent frame and source clock."""
    index = frame['frame_index']
    folder = contained(root, f"{clip['id']}/" + (
        f'crop-{index:02d}/evidence' if crop else f'frame-{index:02d}'))
    manifest = read(folder / 'manifest.json')
    require(manifest['status'] == 'completed' and manifest['source']['sha256'] == clip['source_excerpt']['sha256'],
            'Image extractor source mismatch.')
    require(len(manifest['frames']) == 1, 'Expected one extracted parent frame.')
    parent = manifest['frames'][0]
    require(parent['sha256'] == frame['sha256']
            and parent['width'] == frame['width'] and parent['height'] == frame['height']
            and same_time(parent['decoded_source_seconds'], frame['decoded_clip_seconds'])
            and same_time(frame['decoded_source_seconds'], clip['source_excerpt']['source_offset_seconds'] + frame['decoded_clip_seconds']),
            'Frame identity or source clock mismatch.')
    item = parent
    if crop:
        require(len(manifest['crops']) == 1, 'Expected one crop per frame.')
        item = manifest['crops'][0]
        require(item['parent_frame_sha256'] == frame['sha256'] == crop['parent_frame_sha256']
                and item['sha256'] == crop['sha256'] and item['pixel_xyxy'] == crop['pixel_xyxy']
                and item['box_2d'] == crop['box_2d']
                and same_time(crop['source_seconds'], frame['decoded_source_seconds']),
                'Crop parent, bounds or clock mismatch.')
    return png_bytes(contained(folder, item['path']), item['sha256'], item['width'], item['height'])


def stage_record(root, clip, stage, plan, clip_index):
    role, stage_id = stage['role'], stage['stage_id']
    if role == 'video':
        require(stage_id == 'video', 'Invalid video stage.')
        directory, expected = 'video', plan['prompt_sha256']['video'][clip_index]
    elif role == 'frames':
        require(stage_id == 'frames', 'Invalid frames stage.')
        directory = 'frames'
        expected = plan['prompt_sha256']['frames'].get(str(len(clip['frame_checks'])))
    else:
        require(role == 'crop' and type(stage.get('frame_index')) is int
                and 0 <= stage['frame_index'] < len(clip['frame_checks'])
                and stage_id == f"crop-{stage['frame_index']:02d}", 'Invalid crop stage.')
        directory, expected = stage_id + '/model', plan['prompt_sha256']['crop']
    location = contained(root, f"{clip['id']}/{directory}")
    stored = case._stage_summary(location, role)
    for key, value in stored.items():
        require(stage.get(key) == value, f'Stage summary differs from saved result: {stage_id}/{key}.')
    result = pick(stage, ('role', 'stage_id', 'frame_index', 'status', 'model_requested', 'model_returned',
                         'reported_tokens', 'recording_errors', 'elapsed_seconds', 'navigation_calls', 'navigation_results'))
    result['usage'] = usage(stored.get('usage'))
    if stored.get('error'):
        result['error'] = sanitized_error(stored['error'])
    if stored.get('format_repairs'):
        result['format_repairs'] = [pick(row, ('path', 'raw_value', 'numeric_value')) for row in stored['format_repairs']]
    configured = pick(stage.get('settings', {}), ('thinking', 'max_output_tokens', 'media_resolution', 'automatic_continuation'))
    expected_config = {'thinking': plan['configuration']['video_thinking' if role == 'video' else 'image_thinking'],
                       'max_output_tokens': plan['budget']['video_output_tokens' if role == 'video' else 'image_output_tokens']}
    if role != 'video':
        expected_config.update(media_resolution=plan['configuration']['image_media_resolution'], automatic_continuation=False)
    require(configured == expected_config, 'Stage settings differ from the frozen plan.')
    result['configured_settings'] = configured
    result['settings'] = None
    result['validation_status'] = 'not_started'
    if stored['status'] != 'not_started':
        raw = read(location / 'result.json')
        prompt = (location / 'prompt.txt').read_text()
        require(hashlib.sha256(prompt.encode()).hexdigest() == expected, 'Stage prompt differs from frozen plan.')
        result.update(prompt=prompt, prompt_sha256=expected, provider_status=stored['status'])
        raw_settings = raw.get('settings') or {}
        if role == 'video' and raw_settings:
            raw_settings = {'thinking': raw_settings.get('thinking_level'),
                            **raw_pick(raw_settings, ('max_output_tokens',)),
                            'media_resolution': raw_settings.get('resolution')}
        if raw_settings:
            result['settings'] = pick(raw_settings, ('thinking', 'max_output_tokens', 'media_resolution', 'automatic_continuation', 'attempts'))
            for name in ('thinking', 'max_output_tokens'):
                require(result['settings'].get(name) == configured[name], 'Recorded stage settings differ from the frozen plan.')
            if role != 'video':
                require(result['settings']['media_resolution'] == configured['media_resolution'], 'Image resolution differs from frozen plan.')
        result['settings_status'] = 'recorded' if result['settings'] else 'not_recorded'
        complete_trace = trace_complete(raw, role)
        if not complete_trace:
            require(clip['status'] != 'completed', 'Completed clip has incomplete trace recording.')
            result.update(status='incomplete', validation_status='trace_incomplete')
        elif stored['status'] != 'completed':
            if role == 'frames':
                require(all(f.get('image_observation') is None for f in clip['frame_checks']),
                        'Failed frame stage has purported model observations.')
            elif role == 'crop':
                crop = next(c for c in clip['crops'] if c['frame_index'] == stage['frame_index'])
                require(crop.get('observation') is None, 'Failed crop stage has purported model observations.')
            result['validation_status'] = 'not_completed'
        else:
            parsed = None
            try:
                if role == 'video':
                    parsed = parallel.validate_clip((location / 'analysis.md').read_text(),
                        clip['source_excerpt']['duration_seconds'], plan['configuration']['max_frames_per_clip'])
                elif role == 'frames':
                    parsed = parallel.validate_frames((location / 'response.txt').read_text(), len(clip['frame_checks']))
                else:
                    parsed = case.CropAnalysis.model_validate_json((location / 'response.txt').read_text()).model_dump(mode='json')
            except (ValueError, FileNotFoundError) as exc:
                # Provider completion is separate from valid, locally saved evidence.
                require(clip['status'] != 'completed' and clip.get('error'), 'Completed stage failed evidence validation.')
                if role == 'video':
                    require(not clip['observations'] and not clip['frame_checks'], 'Invalid video response has purported evidence.')
                result.update(status='incomplete', validation_status='failed', error={'class': type(exc).__name__, 'status': None})
            if parsed is not None:
                require(parsed == read(location / 'parsed.json'), 'Saved stage parse differs from its response.')
                if role == 'video':
                    require(parsed['observations'] == [raw_pick(row, case.Observation.model_fields) for row in clip['observations']],
                            'Public observations differ from the saved model response.')
                    require(parsed['continuity_limits'] == clip['continuity_limits'], 'Continuity text differs from saved response.')
                    require(parsed['keyframes'][:len(clip['frame_checks'])] == [f['video_proposal'] for f in clip['frame_checks']],
                            'Frame proposals differ from saved response.')
                elif role == 'frames':
                    require(parsed['frames'] == [f['image_observation'] for f in clip['frame_checks']], 'Frame descriptions differ from saved response.')
                else:
                    crop = next(c for c in clip['crops'] if c['frame_index'] == stage['frame_index'])
                    require(crop.get('observation') == parsed, 'Crop description differs from saved response.')
                result['validation_status'] = 'passed'

    return result


def export_parallel(input_path, out, public_base, *, reviewed=False):
    require(reviewed is True, 'Explicit review of text and media is required.')
    input_path, out = Path(input_path).resolve(), Path(out)
    require(not out.exists() and not out.is_symlink(), 'Publication destination already exists.')
    require(bool(re.fullmatch(r'/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*', public_base)), 'Invalid public base.')
    root, data = input_path.parent, read(input_path)
    require(data['schema_version'] == 2 and data['kind'] == 'parallel_case_inspection'
            and data['status'] in {'completed', 'incomplete'} and data['run']['scored'] is False,
            'Expected a terminal, unscored parallel inspection.')
    plan = data['plan']
    require(0 < len(data['clips']) <= 4 and len(data['clips']) == len(plan['source_intervals']), 'Invalid clip count.')
    output = pick(data, ('schema_version', 'kind', 'status', 'limitations'))
    output.update(publication_reviewed=True, source=public_source(data['source']),
        publication={'source_analysis_sha256': sha256_file(input_path),
                     'review_scope': 'Source clips, selected frames, crops, model text and prompts reviewed for public sharing; no clinical validation.'})
    output['plan'] = pick(plan, ('protocol', 'module_sha256', 'selection_rule', 'event_ids',
                                'indexed_screen_seconds', 'prompt_exclusions'))
    output['plan']['dependency_sha256'] = pick(plan.get('dependency_sha256', {}), ('case_inspection.py', 'video_evidence.py'))
    output['plan']['configuration'] = pick(plan['configuration'], ('max_frames_per_clip', 'max_crops_per_clip',
        'clip_workers', 'max_concurrent_provider_calls', 'crop_selection', 'video_thinking', 'image_thinking', 'image_media_resolution'))
    output['plan']['budget'] = pick(plan['budget'], ('video_calls', 'max_frame_calls', 'max_crop_calls',
        'max_generation_requests', 'video_output_tokens', 'image_output_tokens', 'automatic_retries', 'image_automatic_continuation'))
    output['plan']['source_intervals'] = [pick(item, ('id', 'start_seconds', 'end_seconds')) for item in plan['source_intervals']]
    output['plan']['first_pass_usage_separate'] = usage(plan.get('first_pass_usage_separate'))
    output['run'] = pick(data['run'], ('scored', 'model_requested', 'generation_slots_started', 'reported_tokens',
        'usage_complete', 'elapsed_seconds', 'started_at_utc', 'finished_at_utc', 'cost_usd', 'cost_note',
        'provider_calls_in_flight', 'peak_provider_calls_in_flight'))
    require(output['run'].get('provider_calls_in_flight') == 0
            and 0 <= output['run'].get('peak_provider_calls_in_flight', -1) <= plan['configuration']['max_concurrent_provider_calls'],
            'Invalid terminal concurrency accounting.')
    output['clips'] = []
    with tempfile.TemporaryDirectory(prefix='argon-publication-') as temporary:
        stage = Path(temporary)
        (stage / 'images').mkdir()
        (stage / 'media').mkdir()
        for clip_index, clip in enumerate(data['clips']):
            require(clip['id'] == f'clip-{clip_index+1:03d}' and clip['source_interval'] == plan['source_intervals'][clip_index],
                    'Clip order or interval changed.')
            row = pick(clip, ('id', 'status', 'continuity_limits', 'crop_status'))
            if clip.get('error'):
                recorded = read(contained(root, f"{clip['id']}/failure.json"))
                require(sanitized_error(recorded)['class'] == sanitized_error(clip['error'])['class'], 'Clip error differs from saved failure.')
                row['error'] = sanitized_error(clip['error'])
            row['source_interval'] = pick(clip['source_interval'], ('id', 'start_seconds', 'end_seconds'))
            row['source_excerpt'] = pick(clip['source_excerpt'], ('sha256', 'manifest_sha256', 'duration_seconds',
                'source_offset_seconds', 'has_audio', 'derivative'))
            source = read(contained(root, f"{clip['id']}/source.json"))
            require(all(source[key] == value for key, value in row['source_excerpt'].items()), 'Clip source record mismatch.')
            row['observations'] = []
            for observation in clip['observations']:
                value = case.Observation.model_validate(raw_pick(observation, case.Observation.model_fields)).model_dump(mode='json')
                require(0 <= value['start_seconds'] < value['end_seconds'] <= source['duration_seconds'], 'Invalid observation bounds.')
                for key in ('start', 'end'):
                    require(same_time(observation[f'source_{key}_seconds'], source['source_offset_seconds'] + value[f'{key}_seconds']), 'Observation clock mismatch.')
                value.update(pick(observation, ('source_start_seconds', 'source_end_seconds', 'time_basis')))
                row['observations'].append(value)
            frames = clip['frame_checks']
            require(len(frames) <= 4 and [f['frame_index'] for f in frames] == list(range(len(frames))), 'Invalid frame order/count.')
            row['frame_checks'] = []
            for frame in frames:
                require(same_time(frame['requested_source_seconds'], source['source_offset_seconds'] + frame['video_proposal']['clip_seconds']),
                        'Requested frame clock mismatch.')
                name = f"{clip['id']}-frame-{frame['frame_index']:02d}.png"
                (stage / 'images' / name).write_bytes(verified_image(root, clip, frame))
                value = pick(frame, ('frame_index', 'requested_source_seconds', 'decoded_clip_seconds', 'decoded_source_seconds',
                                     'sha256', 'width', 'height', 'verification_status'))
                value['video_proposal'] = case.Keyframe.model_validate(frame['video_proposal']).model_dump(mode='json')
                value['image_observation'] = parallel.FrameObservation.model_validate(frame['image_observation']).model_dump(mode='json') if frame.get('image_observation') else None
                value.update(image_href=f'{public_base}/images/{name}', image_status='verified')
                row['frame_checks'].append(value)
            row['crops'] = []
            for crop in clip['crops']:
                require(type(crop['frame_index']) is int and 0 <= crop['frame_index'] < len(frames), 'Invalid crop index.')
                value = pick(crop, ('frame_index', 'status', 'source_seconds', 'box_2d', 'pixel_xyxy', 'sha256', 'parent_frame_sha256'))
                if crop.get('sha256'):
                    name = f"{clip['id']}-crop-{crop['frame_index']:02d}.png"
                    (stage / 'images' / name).write_bytes(verified_image(root, clip, frames[crop['frame_index']], crop))
                    value.update(image_href=f'{public_base}/images/{name}', image_status='verified')
                value['observation'] = case.CropAnalysis.model_validate(crop['observation']).model_dump(mode='json') if crop.get('observation') else None
                if crop.get('error'):
                    value['error'] = sanitized_error(crop['error'])
                row['crops'].append(value)
            row['stages'] = [stage_record(root, clip, s, plan, clip_index) for s in clip['stages']]
            media = clip['media']['clip']
            require(media and media['sha256'] == source['sha256'], 'Playable source does not match inspected clip.')
            name = clip['id'] + '.mp4'
            playback = playback_copy(contained(root, f"{clip['id']}/{media['path']}"), stage / 'media' / name,
                expected_sha256=source['sha256'], duration_seconds=source['duration_seconds'], has_audio=source['has_audio'])
            playback['video_href'] = f'{public_base}/media/{name}'
            row['media'] = {'clip': playback, 'previews': []}
            for preview in clip['media']['previews']:
                index = preview['frame_index']
                require(type(index) is int and 0 <= index < len(frames), 'Invalid preview frame.')
                require(0 <= preview['start_seconds'] < preview['end_seconds'] <= source['duration_seconds']
                        and preview['end_seconds'] - preview['start_seconds'] <= 6.01,
                        'GIF interval exceeds selected clip.')
                require(preview['source_sha256'] == source['sha256']
                        and preview['start_seconds'] <= preview['decoded_first_seconds'] <= preview['decoded_last_seconds'] < preview['end_seconds']
                        and same_time(preview['source_start_seconds'], source['source_offset_seconds'] + preview['start_seconds'])
                        and same_time(preview['source_end_seconds'], source['source_offset_seconds'] + preview['end_seconds'])
                        and preview['fps'] == 4 and preview['muted'] is True, 'GIF source or clock mismatch.')
                content = contained(root, f"{clip['id']}/{preview['path']}").read_bytes()
                require(len(content) <= 8*1024*1024 and content[:6] in {b'GIF87a', b'GIF89a'}
                        and struct.unpack('<HH', content[6:10]) == (preview['width'], preview['height'])
                        and hashlib.sha256(content).hexdigest() == preview['sha256'], 'GIF bytes/dimensions mismatch.')
                name = f"{clip['id']}-frame-{index:02d}.gif"
                (stage / 'media' / name).write_bytes(content)
                value = pick(preview, ('frame_index', 'sha256', 'source_sha256', 'size_bytes', 'start_seconds', 'end_seconds',
                    'source_start_seconds', 'source_end_seconds', 'decoded_first_seconds', 'decoded_last_seconds', 'fps', 'muted', 'width', 'height', 'derivative'))
                value['preview_href'] = f'{public_base}/media/{name}'
                row['media']['previews'].append(value)
            output['clips'].append(row)
        known = [s['reported_tokens'] for c in output['clips'] for s in c['stages'] if type(s.get('reported_tokens')) is int]
        require(output['run']['reported_tokens'] == sum(known)
                and output['run']['usage_complete'] == (len(known) == output['run']['generation_slots_started']),
                'Run usage differs from saved stage results.')
        require((output['status'] == 'completed') == all(c['status'] == 'completed' for c in output['clips']),
                'Overall completion differs from clip results.')
        no_private_text(output)
        (stage / 'analysis.json').write_text(json.dumps(output, indent=2, allow_nan=False) + '\n')
        shutil.copytree(stage, out)
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--public-base', required=True)
    parser.add_argument('--reviewed', action='store_true')
    args = parser.parse_args()
    result = export_parallel(args.input, args.out, args.public_base, reviewed=args.reviewed)
    print(json.dumps({'status': result['status'], 'clips': len(result['clips'])}))
