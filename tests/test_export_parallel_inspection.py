import json
from pathlib import Path

import pytest

from scripts import export_parallel_inspection as export
from scripts.prepare_video import sha256_file
from test_parallel_inspection import sources, Provider, run  # noqa: F401


@pytest.fixture
def completed(sources, tmp_path):  # noqa: F811 - imported pytest fixture
    run(sources, tmp_path, Provider(count=2), max_frames=2, max_crops=2)
    return tmp_path / 'run/case-analysis.json'


def publish(source, out):
    return export.export_parallel(source, out, '/cases/test-workflow', reviewed=True)


def test_publication_has_playable_clips_gifs_and_verified_pixels(completed, tmp_path):
    out = tmp_path / 'public'
    result = publish(completed, out)
    assert result['status'] == 'completed'
    assert result['run']['scored'] is False
    assert len(result['clips']) == 2
    for clip in result['clips']:
        assert clip['media']['clip']['source_sha256'] == clip['source_excerpt']['sha256']
        assert len(clip['media']['previews']) == len(clip['frame_checks']) == len(clip['crops']) == 2
        for item, folder, href in [(clip['media']['clip'], 'media', 'video_href'),
                *[(item, 'media', 'preview_href') for item in clip['media']['previews']],
                *[(item, 'images', 'image_href') for item in clip['frame_checks'] + clip['crops']]]:
            assert sha256_file(out / folder / Path(item[href]).name) == item['sha256']
    text = (out / 'analysis.json').read_text()
    assert str(tmp_path) not in text and 'PRIVATE_PROVIDER' not in text
    assert 'VIDEO_CLAIM_NOT_IN_IMAGE_PROMPT' in text  # original proposal preserved


@pytest.mark.parametrize('mutation', ['pixel', 'crop_parent', 'frame_time', 'gif', 'prompt', 'private_text', 'clip_hash'])
def test_tampering_fails_before_publication(completed, tmp_path, mutation):
    data = json.loads(completed.read_text())
    clip, root = data['clips'][0], completed.parent
    if mutation == 'pixel':
        (root / clip['id'] / clip['frame_checks'][0]['path']).write_bytes(b'changed')
    elif mutation == 'crop_parent':
        clip['crops'][0]['parent_frame_sha256'] = '0'*64
    elif mutation == 'frame_time':
        clip['frame_checks'][0]['decoded_source_seconds'] += 1
    elif mutation == 'gif':
        (root / clip['id'] / clip['media']['previews'][0]['path']).write_bytes(b'changed')
    elif mutation == 'prompt':
        (root / clip['id'] / 'video/prompt.txt').write_text('different instruction')
    elif mutation == 'private_text':
        clip['observations'][0]['uncertainty'] = '/Users/private/secret'
    elif mutation == 'clip_hash':
        clip['media']['clip']['sha256'] = '0'*64
    completed.write_text(json.dumps(data))
    out = tmp_path / 'public'
    with pytest.raises(ValueError):
        publish(completed, out)
    assert not out.exists()


def test_review_and_new_destination_required(completed, tmp_path):
    out = tmp_path / 'public'
    with pytest.raises(ValueError, match='review'):
        export.export_parallel(completed, out, '/cases/test-workflow')
    publish(completed, out)
    digest = sha256_file(out / 'analysis.json')
    with pytest.raises(ValueError, match='already exists'):
        publish(completed, out)
    assert sha256_file(out / 'analysis.json') == digest


def test_failed_model_stage_remains_visible_with_other_evidence(sources, tmp_path):  # noqa: F811
    run(sources, tmp_path, Provider(count=1, fail_crops=True), max_frames=1, max_crops=1)
    result = publish(tmp_path / 'run/case-analysis.json', tmp_path / 'public')
    assert result['status'] == 'incomplete'
    assert result['run']['usage_complete'] is False
    assert all(c['crops'][0]['status'] == 'failed' for c in result['clips'])
    assert all(c['crops'][0]['image_status'] == 'verified' for c in result['clips'])


@pytest.mark.parametrize('location', ['run','stage','config','list','source'])
def test_typed_public_fields_reject_nested_private_payloads(completed,tmp_path,location):
    data=json.loads(completed.read_text())
    injected={'signature':'PRIVATE_OPAQUE_VALUE'}
    if location=='run': data['run']['cost_note']=injected
    elif location=='stage': data['clips'][0]['stages'][0]['model_returned']=injected
    elif location=='config': data['plan']['configuration']['crop_selection']=injected
    elif location=='list': data['limitations']=[injected]
    else: data['source']['url']=injected
    completed.write_text(json.dumps(data))
    out=tmp_path/'public'
    with pytest.raises(ValueError): publish(completed,out)
    assert not out.exists()


@pytest.mark.parametrize('mutation', ['summary_only','recorded_errors','interaction_errors','tokens','observation'])
def test_saved_stage_and_trace_integrity_are_required(completed,tmp_path,mutation):
    data=json.loads(completed.read_text())
    stage=data['clips'][0]['stages'][0]
    result_path=completed.parent/'clip-001/video/result.json'
    raw=json.loads(result_path.read_text())
    if mutation=='summary_only': stage['recording_errors']=7
    elif mutation=='recorded_errors':
        stage['recording_errors']=raw['recording_errors']=7
        result_path.write_text(json.dumps(raw))
    elif mutation=='interaction_errors':
        raw['interaction_recording_errors']=[{'error':'private trace failure'}]
        result_path.write_text(json.dumps(raw))
    elif mutation=='tokens': data['run']['reported_tokens']+=500
    else: data['clips'][0]['observations'][0]['visible_actions']=['Invented action.']
    completed.write_text(json.dumps(data))
    with pytest.raises(ValueError): publish(completed,tmp_path/'public')
    assert not (tmp_path/'public').exists()


def test_local_validation_failure_is_visible_and_not_provider_success(sources,tmp_path):  # noqa: F811
    run(sources,tmp_path,Provider(count=1,fail_first_video=True),max_frames=1,max_crops=1)
    result=publish(tmp_path/'run/case-analysis.json',tmp_path/'public')
    clip=result['clips'][0]
    assert clip['status']=='incomplete'
    assert clip['error']['class']=='ValidationError'
    assert clip['stages'][0]['provider_status']=='completed'
    assert clip['stages'][0]['status']=='incomplete'
    assert clip['stages'][0]['validation_status']=='failed'
    assert result['clips'][1]['status']=='completed'


def test_actual_settings_and_peak_concurrency_are_preserved(completed,tmp_path):
    result=publish(completed,tmp_path/'public')
    assert result['run']['peak_provider_calls_in_flight']==2
    assert result['run']['provider_calls_in_flight']==0
    assert result['plan']['configuration']['video_thinking']=='high'
    for clip in result['clips']:
        for stage in clip['stages']:
            assert stage['configured_settings']['thinking']=='high'
            if stage['role']=='video':
                # The fake provider intentionally omitted settings; don't invent them.
                assert stage['settings'] is None and stage['settings_status']=='not_recorded'
            else:
                assert stage['settings']['thinking']=='high'
                assert stage['settings']['max_output_tokens']==8192
                assert stage['settings']['media_resolution']=='high'


def test_secret_source_query_is_rejected(completed,tmp_path):
    data=json.loads(completed.read_text())
    data['source']['url']='https://example.test/video?X-Amz-Signature=private'
    completed.write_text(json.dumps(data))
    with pytest.raises(ValueError): publish(completed,tmp_path/'public')
    assert not (tmp_path/'public').exists()
