"""Export real synthetic PNGs from the existing fake-provider inspection fixture."""
import json
import hashlib
from pathlib import Path
import shutil

import pytest

from scripts import case_inspection, export_case_inspection as export
from scripts.export_case_benchmark import public_usage
from scripts.prepare_video import sha256_file
from test_case_inspection import source, video_runner, image_factory, frame_answer, crop_answer, clip_answer


@pytest.fixture
def completed(source, tmp_path):
    index, acquisition, _ = source
    root = tmp_path / 'private-run'
    factory, _ = image_factory([frame_answer(), crop_answer()])
    case_inspection.inspect_case(index, 'case-01', [acquisition], root,
                                 video_runner=video_runner(), image_client_factory=factory)
    return root / 'case-analysis.json'


def execute(path, out, **kwargs):
    return export.export_inspection(path, out, '/cases/reviewed-fixture', reviewed=True, **kwargs)


def test_reviewed_export_contains_only_verified_images_allowed_text_and_exact_prompts(completed, tmp_path):
    private = json.loads(completed.read_text())
    private['provider_uri'] = 'gs://private/resource'
    private['source']['path'] = '/Users/private/recording.mp4'
    private['run']['interaction_id'] = 'PRIVATE_INTERACTION'
    private['plan']['first_pass_prior_attempts_separate'][0]['provider_id'] = 'PRIVATE_PROVIDER'
    completed.write_text(json.dumps(private))
    out = tmp_path / 'public'
    result = execute(completed, out)
    assert result['publication_reviewed'] is True and result['run']['scored'] is False
    text = (out / 'analysis.json').read_text()
    assert not any(value in text for value in ('gs://', '/Users/', str(tmp_path), 'PRIVATE_INTERACTION', 'PRIVATE_PROVIDER'))
    clip = result['clips'][0]
    assert clip['crop_analysis']['frame_index'] == 1
    assert clip['crop_analysis']['image_status'] == 'verified'
    for frame in clip['frame_checks']:
        assert sha256_file(out / 'images' / Path(frame['image_href']).name) == frame['sha256']
    assert sha256_file(out / 'images' / Path(clip['crop_analysis']['image_href']).name) == clip['crop_analysis']['sha256']
    assert clip['stages'][0]['prompt'] == (completed.parent / 'clip-001/video/prompt.txt').read_text()
    assert clip['stages'][1]['prompt'] == (completed.parent / 'clip-001/frames-model/prompt.txt').read_text()
    assert clip['stages'][2]['prompt'] == (completed.parent / 'clip-001/crop-model/prompt.txt').read_text()
    assert {str(path.relative_to(out)) for path in out.rglob('*') if path.is_file()} == {
        'analysis.json', 'images/clip-001-frame-00.png', 'images/clip-001-frame-01.png', 'images/clip-001-crop.png'}
    assert result['plan']['first_pass_prior_attempts_separate'] == [{'status': 'failed', 'usage': None}]


def test_review_and_new_destination_are_required(completed, tmp_path):
    out = tmp_path / 'public'
    with pytest.raises(ValueError, match='reviewed'):
        export.export_inspection(completed, out, '/cases/fixture')
    assert not out.exists()
    execute(completed, out)
    before = (out / 'analysis.json').read_bytes()
    with pytest.raises(ValueError, match='overwrite'):
        execute(completed, out)
    assert (out / 'analysis.json').read_bytes() == before


def test_measured_submillisecond_source_anchor_is_preserved_without_rounding_frames(source, tmp_path):
    index, acquisition, _ = source
    value = json.loads(acquisition.read_text())
    offset = 100.0009333333333
    value['source_seconds_equals_excerpt_seconds_plus'] = offset
    value['first_source_frame']['decoded_source_seconds'] = offset
    acquisition.write_text(json.dumps(value))
    root = tmp_path / 'measured-run'
    factory, _ = image_factory([frame_answer(), crop_answer()])
    case_inspection.inspect_case(index, 'case-01', [acquisition], root,
                                 video_runner=video_runner(), image_client_factory=factory)
    result = execute(root / 'case-analysis.json', tmp_path / 'public')
    clip = result['clips'][0]
    assert clip['source_interval']['start_seconds'] == 100
    assert clip['source_excerpt']['source_offset_seconds'] == offset
    for frame in clip['frame_checks']:
        assert frame['decoded_source_seconds'] == offset + frame['decoded_clip_seconds']
        assert frame['image_status'] == 'verified'
    crop = clip['crop_analysis']
    assert crop['source_seconds'] == clip['frame_checks'][crop['frame_index']]['decoded_source_seconds']
    assert crop['image_status'] == 'verified'


def test_legacy_requested_start_remains_valid_without_measured_offset(completed, tmp_path):
    data = json.loads(completed.read_text())
    del data['clips'][0]['source_excerpt']['source_offset_seconds']
    completed.write_text(json.dumps(data))
    result = execute(completed, tmp_path / 'public')
    assert 'source_offset_seconds' not in result['clips'][0]['source_excerpt']
    assert all(frame['image_status'] == 'verified' for frame in result['clips'][0]['frame_checks'])


@pytest.mark.parametrize('offset', [100.002, 99.998, None, True, '100', float('nan'), float('inf')])
def test_invalid_measured_offset_fails_before_publication(completed, tmp_path, offset):
    data = json.loads(completed.read_text())
    data['clips'][0]['source_excerpt']['source_offset_seconds'] = offset
    completed.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='source offset'):
        execute(completed, tmp_path / 'public')
    assert not (tmp_path / 'public').exists()


def test_valid_offset_does_not_relax_exact_frame_clock_check(completed, tmp_path):
    data = json.loads(completed.read_text())
    data['clips'][0]['source_excerpt']['source_offset_seconds'] = 100.0009333333333
    completed.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='source clock mismatch'):
        execute(completed, tmp_path / 'public')
    assert not (tmp_path / 'public').exists()


@pytest.mark.parametrize('mutation', ['frame_bytes', 'crop_bytes', 'frame_clock', 'crop_parent', 'source_hash', 'prompt', 'path_escape', 'private_text', 'incomplete'])
def test_bad_evidence_aborts_before_creating_public_output(completed, tmp_path, mutation):
    root = completed.parent
    manifest_path = root / 'clip-001/frame-00/manifest.json'
    manifest = json.loads(manifest_path.read_text())
    data = json.loads(completed.read_text())
    if mutation == 'frame_bytes':
        (manifest_path.parent / manifest['frames'][0]['path']).write_bytes(b'Changed pixels')
    elif mutation == 'crop_bytes':
        (root / 'clip-001/crop-evidence/crop-000.png').write_bytes(b'Changed crop')
    elif mutation == 'frame_clock':
        data['clips'][0]['frame_checks'][0]['decoded_source_seconds'] += 1
    elif mutation == 'crop_parent':
        path = root / 'clip-001/crop-evidence/manifest.json'
        value = json.loads(path.read_text()); value['crops'][0]['parent_frame_sha256'] = 'wrong'
        path.write_text(json.dumps(value))
    elif mutation == 'source_hash':
        manifest['source']['sha256'] = 'wrong'
    elif mutation == 'prompt':
        (root / 'clip-001/video/prompt.txt').write_text('Changed prompt')
    elif mutation == 'path_escape':
        manifest['frames'][0]['path'] = '../../../outside.png'
    elif mutation == 'private_text':
        data['clips'][0]['observations'][0]['uncertainty'] = '/Users/private/patient.json'
    else:
        data['status'] = 'incomplete'
    completed.write_text(json.dumps(data)); manifest_path.write_text(json.dumps(manifest))
    out = tmp_path / 'public'
    with pytest.raises(ValueError):
        execute(completed, out)
    assert not out.exists()


def test_missing_images_remain_explicitly_unavailable(completed, tmp_path):
    root = completed.parent
    (root / 'clip-001/frame-00/frame-000.png').unlink()
    (root / 'clip-001/crop-evidence/crop-000.png').unlink()
    result = execute(completed, tmp_path / 'public')
    clip = result['clips'][0]
    assert clip['frame_checks'][0]['image_href'] is None
    assert clip['frame_checks'][0]['image_status'] == 'not_available'
    assert clip['crop_analysis']['image_href'] is None
    assert clip['crop_analysis']['image_status'] == 'not_available'
    assert len(list((tmp_path / 'public/images').glob('*.png'))) == 1


def test_no_proposed_frame_or_crop_stays_null(source, tmp_path):
    index, acquisition, _ = source
    root = tmp_path / 'private-run'
    case_inspection.inspect_case(index, 'case-01', [acquisition], root,
                                 video_runner=video_runner(clip_answer(keyframes=False)))
    result = execute(root / 'case-analysis.json', tmp_path / 'public')
    clip = result['clips'][0]
    assert clip['frame_checks'] == [] and clip['crop_analysis'] is None
    assert clip['stages'][1]['prompt'] is None and clip['stages'][2]['prompt'] is None
    assert not (tmp_path / 'public/images').exists()


@pytest.mark.parametrize('base', ['https://example.test/public', '//example.test', '/cases/../private', '/cases/a?token=secret'])
def test_public_asset_base_cannot_escape(completed, tmp_path, base):
    with pytest.raises(ValueError, match='root-relative'):
        export.export_inspection(completed, tmp_path / 'public', base, reviewed=True)


@pytest.fixture
def recovered(completed, tmp_path):
    root=tmp_path/'recovered';prior=root/'prior-run';shutil.copytree(completed.parent,prior)
    data=json.loads(completed.read_text())
    original={**data,'status':'incomplete'}
    (prior/'case-analysis.json').write_text(json.dumps(original))
    for stage in data['clips'][0]['stages']:
        stage['origin']='new_provider_request' if stage['role']=='crop' else 'saved_response_replay'
    for folder in ('crop-model','crop-evidence'):
        shutil.copytree(prior/'clip-001'/folder,root/'clip-001'/folder)
    inventory={str(path.relative_to(prior)):sha256_file(path) for path in prior.rglob('*') if path.is_file()}
    (root/'replayed-artifacts.json').write_text(json.dumps(inventory))
    data['recovery']={'protocol':'canonical_box_integer_recovery_v1','original_run_sha256':sha256_file(prior/'case-analysis.json'),
        'original_artifact_tree_sha256':hashlib.sha256(json.dumps(inventory,sort_keys=True).encode()).hexdigest(),
        'original_status':'incomplete','format_repairs':[{'path':'frames.0.region.box_2d.2','raw_value':'696','numeric_value':696}],
        'prior_reported_tokens':15,'new_reported_tokens':5}
    result=root/'case-analysis.json';result.write_text(json.dumps(data));return result


def test_recovery_uses_verified_prior_frames_and_exact_prompts_with_new_crop(recovered,tmp_path):
    result=execute(recovered,tmp_path/'public')
    assert len(list((tmp_path/'public/images').glob('*.png')))==3
    assert result['recovery']['original_status']=='incomplete'
    assert result['recovery']['format_repairs'][0]=={'field':'frames.0.region.box_2d.2','raw_value':'696','numeric_value':696}
    assert result['clips'][0]['stages'][0]['origin']=='saved_response_replay'
    assert result['clips'][0]['stages'][2]['origin']=='new_provider_request'
    assert result['clips'][0]['stages'][0]['prompt']==(recovered.parent/'prior-run/clip-001/video/prompt.txt').read_text()


@pytest.mark.parametrize('mutation',['bytes','inventory','unknown_origin','unknown_protocol'])
def test_recovery_export_rejects_changed_original_tree_or_unsupported_routing(recovered,tmp_path,mutation):
    data=json.loads(recovered.read_text())
    if mutation=='bytes':(recovered.parent/'prior-run/clip-001/video/prompt.txt').write_text('mutated')
    elif mutation=='inventory':(recovered.parent/'replayed-artifacts.json').write_text('{}')
    elif mutation=='unknown_origin':data['clips'][0]['stages'][0]['origin']='../../escape'
    else:data['recovery']['protocol']='unknown'
    recovered.write_text(json.dumps(data))
    with pytest.raises(ValueError):execute(recovered,tmp_path/'public')
    assert not (tmp_path/'public').exists()


@pytest.fixture
def clip_key_recovered(source, tmp_path):
    index, acquisition, _ = source
    original = tmp_path / 'key-failure'
    answer = clip_answer()
    answer[' observations'] = answer.pop('observations')
    with pytest.raises(ValueError):
        case_inspection.inspect_case(index, 'case-01', [acquisition], original, video_runner=video_runner(answer))
    factory, _ = image_factory([frame_answer(), crop_answer()])
    recovered = tmp_path / 'key-recovery'
    case_inspection.recover_clip_key_format(original, recovered, image_client_factory=factory)
    return recovered / 'case-analysis.json'


def test_exact_clip_key_recovery_preserves_original_audit_and_new_images(clip_key_recovered, tmp_path):
    result = execute(clip_key_recovered, tmp_path / 'public')
    repair = {'field': '$[" observations"]', 'raw_value': ' observations', 'normalized_value': 'observations'}
    assert result['recovery']['protocol'] == 'exact_clip_observations_key_recovery_v1'
    assert result['recovery']['format_repairs'] == [repair]
    assert result['clips'][0]['stages'][0]['format_repairs'] == [repair]
    assert result['clips'][0]['stages'][0]['original_validation_status'] == 'failed'
    assert result['clips'][0]['stages'][0]['prompt'] == (clip_key_recovered.parent / 'prior-run/clip-001/video/prompt.txt').read_text()
    assert result['clips'][0]['stages'][1]['prompt'] == (clip_key_recovered.parent / 'clip-001/frames-model/prompt.txt').read_text()
    assert len(list((tmp_path / 'public/images').glob('*.png'))) == 3


@pytest.mark.parametrize('mutation', ['different_repair', 'original_bytes', 'normalized_content', 'stage_origin', 'stage_repair'])
def test_clip_key_recovery_rejects_any_other_repair_or_changed_artifacts(clip_key_recovered, tmp_path, mutation):
    data = json.loads(clip_key_recovered.read_text())
    if mutation == 'different_repair':
        data['recovery']['format_repairs'][0]['normalized_value'] = 'other_key'
    elif mutation == 'original_bytes':
        (clip_key_recovered.parent / 'prior-run/clip-001/video/analysis.md').write_text('{}')
    elif mutation == 'normalized_content':
        (clip_key_recovered.parent / 'clip-001/video/analysis.md').write_text('{}')
    elif mutation == 'stage_origin':
        data['clips'][0]['stages'][1]['origin'] = 'saved_response_replay'
    else:
        data['clips'][0]['stages'][0]['format_repairs'] = []
    clip_key_recovered.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        execute(clip_key_recovered, tmp_path / 'public')
    assert not (tmp_path / 'public').exists()


def test_both_exporters_preserve_interactions_and_generatecontent_usage_breakdowns():
    value={'total_tokens':100,'total_input_tokens':10,'total_output_tokens':20,'total_tool_use_tokens':60,
        'total_thought_tokens':10,'input_tokens_by_modality':[{'modality':'text','tokens':10,'provider_id':'private'}],
        'tool_use_tokens_by_modality':[{'modality':'video','tokens':60}],
        'prompt_tokens_details':[{'modality':'IMAGE','token_count':7}],
        'candidates_tokens_details':[{'modality':'TEXT','token_count':20}], 'private':'do not export'}
    expected={key:item for key,item in value.items() if key!='private'}
    expected['input_tokens_by_modality']=[{'modality':'text','tokens':10}]
    assert export.usage(value)==expected
    assert public_usage(value)==expected
    assert export.usage({'total_input_tokens':True,'input_tokens_by_modality':[{'modality':'text','tokens':'10'}]})=={}
