"""Actual synthetic source frames, fake SDK answers; no network/model calls."""
import copy
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

from google.genai import types
from imageio_ffmpeg import get_ffmpeg_exe
import pytest

from scripts import case_inspection as case
from scripts.prepare_video import sha256_file


def index_payload(events=None):
    return {'source': {'url':'https://example.test/synthetic-video','duration_seconds':2000},
        'analysis': {'summary':'SECRET_GOLD_NOT_IN_PROMPTS','recording_structure':'Synthetic training source.',
            'patient_threads':[{'id':'case-01','label':'SECRET_GOLD_NOT_IN_PROMPTS',
                'summary':'SECRET_GOLD_NOT_IN_PROMPTS','continuity_basis':'Scripted fixture.'}],
            'chapters':[{'id':'chapter-01','start_seconds':0,'end_seconds':2000,
                'title':'Fixture','summary':'Fixture','thread_ids':['case-01']}],
            'events': events or [{'id':'event-01','start_seconds':100,'end_seconds':102,
                'thread_id':'case-01','category':'procedure','evidence_type':'visible',
                'summary':'SECRET_GOLD_NOT_IN_PROMPTS','uncertainty':'Unverified fixture.'}],
            'unresolved_questions':[],'limitations':['Synthetic fixture.']},
        'run': {'usage': {'total_tokens':111}, 'prior_attempts':[{'status':'failed','usage':None}]}}


@pytest.fixture
def source(tmp_path):
    video=tmp_path/'source-excerpt.mp4'
    subprocess.run([get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-nostdin','-n',
        '-f','lavfi','-i','testsrc=size=64x48:rate=10:duration=2',
        '-c:v','libx264','-pix_fmt','yuv444p',str(video)],check=True,capture_output=True)
    index=tmp_path/'index.json'
    index.write_text(json.dumps(index_payload()))
    manifest=tmp_path/'source-acquisition.json'
    value={'status':'completed','source_url':'https://example.test/synthetic-video',
        'first_pass_sha256':sha256_file(index),
        'requested_source_interval':{'start_seconds':100,'end_seconds':102,'end_exclusive':True},
        'source_seconds_equals_excerpt_seconds_plus':100,
        'first_source_frame':{'decoded_source_seconds':100,'width':64,'height':48},
        'first_encoded_frame':{'decoded_source_seconds':0,'width':64,'height':48},
        'excerpt':{'path':video.name,'sha256':sha256_file(video),'duration_seconds':2,'has_audio':False},
        'derivative':'Synthetic test video, not a patient recording.'}
    manifest.write_text(json.dumps(value))
    return index,manifest,video


def clip_answer(keyframes=True):
    return {'observations':[{'start_seconds':0,'end_seconds':2,'view':'unclear',
        'visible_actions':['Synthetic colored pattern.'],'audible_or_narrated':[], 'on_screen_text':[],
        'visible_staff_count':None,'staff_count_basis':'No staff in this fixture.',
        'uncertainty':'Synthetic test only.'}], 'continuity_limits':['Not clinical footage.'],
        'keyframes':([{'clip_seconds':.2,'visible_reason':'VIDEO_EXPECTATION_NOT_IN_FRAME_PROMPT'},
                      {'clip_seconds':1.2,'visible_reason':'VIDEO_EXPECTATION_NOT_IN_FRAME_PROMPT'}] if keyframes else [])}


def frame_answer(region=True):
    return {'frames':[{'frame_index':i,'visible_description':'Visible synthetic pattern.',
        'manual_action_visible':bool(region and i==1),'visible_staff_count':None,
        'uncertainty':'Synthetic fixture.',
        'region':{'box_2d':[0,0,500,500],'visible_reason':'Test crop only.'} if region and i==1 else None} for i in range(2)]}


def crop_answer():
    return {'visible_description':'Source pixels only.','added_visible_detail':['Pattern is isolated.'],
            'not_established':['No clinical meaning.'],'same_frame_consistency':'Same test pattern.'}


def video_runner(answer=None, status='completed'):
    answer=clip_answer() if answer is None else answer
    def run(video,out,**kwargs):
        out.mkdir()
        (out/'prompt.txt').write_text(kwargs['prompt_override'])
        (out/'analysis.md').write_text(answer if isinstance(answer,str) else json.dumps(answer))
        result={'status':status,'source':{'sha256':sha256_file(video)},
            'model_requested':case.MODEL,'model_returned':case.MODEL,'usage':{'total_tokens':10},
            'recording_errors':0,'interaction_recording_errors':[], 'interaction_id':'PRIVATE_PROVIDER_ID',
            'file_cleanup':{'api_accepted':True},'interaction_cleanup':{'api_accepted':True},
            'navigation_calls':1,'navigation_results':1}
        (out/'result.json').write_text(json.dumps(result))
        return result
    return Mock(side_effect=run)


def image_factory(answers):
    answers=iter(answers)
    calls=[]
    def factory():
        def generate_content(**kwargs):
            calls.append(kwargs)
            answer=next(answers)
            if isinstance(answer,Exception):
                raise answer
            return types.GenerateContentResponse(model_version=case.MODEL,
                candidates=[types.Candidate(finish_reason='STOP',content=types.Content(role='model',
                    parts=[types.Part.from_text(text=json.dumps(answer))]))],
                usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=3,
                    candidates_token_count=2,total_token_count=5))
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content),close=Mock())
    return factory,calls


def test_plan_merges_adjacency_and_splits_without_adding_or_losing_footage(tmp_path):
    data=index_payload()
    template=data['analysis']['events'][0]
    data['analysis']['events']=[{**template,'id':f'event-{i+1:02d}','start_seconds':start,'end_seconds':end}
        for i,(start,end) in enumerate([(10,200),(200,350),(1000,1050)])]
    path=tmp_path/'index.json';path.write_text(json.dumps(data))
    plan=case.build_case_plan(path,'case-01')
    assert [(x['start_seconds'],x['end_seconds']) for x in plan['source_intervals']]==[(10,310),(310,350),(1000,1050)]
    assert plan['indexed_screen_seconds']==390
    assert plan['budget']['max_generation_requests']==9
    assert plan['first_pass_usage_separate']['total_tokens']==111
    assert plan['first_pass_prior_attempts_separate'][0]['usage'] is None
    assert 'SECRET_GOLD_NOT_IN_PROMPTS' not in json.dumps(plan)
    assert plan['module_sha256']==sha256_file(Path(case.__file__))


def test_large_case_is_rejected_not_truncated(tmp_path):
    data=index_payload();data['analysis']['events'][0].update(start_seconds=0,end_seconds=1500)
    path=tmp_path/'index.json';path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='exceeds four clips'):
        case.build_case_plan(path,'case-01')


def test_explicit_subset_is_frozen_chronologically_and_default_stays_all(tmp_path):
    data=index_payload();template=data['analysis']['events'][0]
    data['analysis']['events']=[{**template,'id':f'event-{i:02d}','start_seconds':start,'end_seconds':end}
        for i,(start,end) in enumerate([(10,20),(30,40),(50,60)],1)]
    path=tmp_path/'index.json';path.write_text(json.dumps(data))
    subset=case.build_case_plan(path,'case-01',selected_event_ids=['event-03','event-01'])
    assert subset['event_ids']==['event-01','event-03']
    assert subset['selected_event_ids']==['event-01','event-03']
    assert subset['indexed_screen_seconds']==20 and 'declared subset' in subset['selection_rule']
    assert [(c['start_seconds'],c['end_seconds']) for c in subset['source_intervals']]==[(10,20),(50,60)]
    full=case.build_case_plan(path,'case-01')
    assert full['selected_event_ids'] is None and full['indexed_screen_seconds']==30
    assert 'All events linked' in full['selection_rule']


@pytest.mark.parametrize('ids',[[],['event-01','event-01'],['missing'],[1],'event-01'])
def test_invalid_explicit_event_subset_rejected(tmp_path,ids):
    path=tmp_path/'index.json';path.write_text(json.dumps(index_payload()))
    with pytest.raises(ValueError,match='Selected event IDs'):
        case.build_case_plan(path,'case-01',selected_event_ids=ids)


def test_event_from_other_case_is_not_allowed_in_subset(tmp_path):
    data=index_payload()
    data['analysis']['patient_threads'].append({**data['analysis']['patient_threads'][0],'id':'case-02'})
    data['analysis']['events'].append({**data['analysis']['events'][0],'id':'event-02','thread_id':'case-02','start_seconds':120,'end_seconds':122})
    path=tmp_path/'index.json';path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='Selected event IDs'):
        case.build_case_plan(path,'case-01',selected_event_ids=['event-02'])


@pytest.mark.parametrize('mutation', ['hash','index','url','nan','anchor','interval','escape'])
def test_acquisition_mismatch_rejected_before_outputs_or_api(source,tmp_path,mutation):
    index,manifest,_=source
    value=json.loads(manifest.read_text())
    if mutation=='hash':value['excerpt']['sha256']='incorrect'
    if mutation=='index':value['first_pass_sha256']='incorrect'
    if mutation=='url':value['source_url']='https://example.test/other'
    if mutation=='nan':value['source_seconds_equals_excerpt_seconds_plus']=float('nan')
    if mutation=='anchor':value['first_encoded_frame']['width']=65
    if mutation=='interval':value['requested_source_interval']['start_seconds']=99
    if mutation=='escape':value['excerpt']['path']='../outside.mp4'
    manifest.write_text(json.dumps(value))
    out=tmp_path/'run';runner=video_runner()
    with pytest.raises(ValueError):case.inspect_case(index,'case-01',[manifest],out,video_runner=runner)
    assert not out.exists()
    runner.assert_not_called()


def test_full_pipeline_preserves_source_pixels_neutral_prompts_and_usage(source,tmp_path):
    index,manifest,_=source
    runner=video_runner();factory,calls=image_factory([frame_answer(),crop_answer()])
    out=tmp_path/'run'
    result=case.inspect_case(index,'case-01',[manifest],out,video_runner=runner,image_client_factory=factory)
    assert result['status']=='completed' and result['publication_reviewed'] is False
    assert result['run']['generation_slots_started']==3
    assert result['run']['reported_tokens']==20 and result['run']['usage_complete']
    assert result['run']['scored'] is False
    clip=result['clips'][0]
    assert clip['source_excerpt']['source_offset_seconds']==100
    assert clip['observations'][0]['source_start_seconds']==100
    assert clip['observations'][0]['source_end_seconds']==102
    assert clip['frame_checks'][0]['decoded_source_seconds']==100.2
    assert clip['frame_checks'][0]['verification_status']=='frame_model_reports_no_manual_action'
    assert clip['crop_analysis']['frame_index']==1
    assert clip['crop_analysis']['pixel_xyxy']==[0,0,32,24]
    parent=json.loads((out/'clip-001/crop-evidence/manifest.json').read_text())
    assert parent['frames'][0]['sha256']==clip['frame_checks'][1]['sha256']
    assert clip['crop_status']=='completed'
    assert len(calls)==2
    for request in calls:
        prompt=request['contents'][0].parts[0].text
        assert 'SECRET_GOLD_NOT_IN_PROMPTS' not in prompt
        assert 'VIDEO_EXPECTATION_NOT_IN_FRAME_PROMPT' not in prompt
        assert request['config'].automatic_continuation is False
        assert request['config'].max_output_tokens==4096
    public=(out/'case-analysis.json').read_text()
    assert 'PRIVATE_PROVIDER_ID' not in public
    assert str(tmp_path) not in public
    assert 'source-excerpt.mp4' not in public
    assert json.loads((out/'first-pass-index.json').read_text())==json.loads(index.read_text())


@pytest.mark.parametrize('keyframes,regions,expected_calls,crop_status',[(False,False,1,'no_keyframe_proposed'),(True,False,2,'no_region_proposed')])
def test_absent_evidence_stops_without_substitution(source,tmp_path,keyframes,regions,expected_calls,crop_status):
    index,manifest,_=source
    factory,calls=image_factory([frame_answer(region=regions)])
    result=case.inspect_case(index,'case-01',[manifest],tmp_path/'run',video_runner=video_runner(clip_answer(keyframes)),image_client_factory=factory)
    assert result['run']['generation_slots_started']==expected_calls
    assert result['clips'][0]['crop_status']==crop_status
    assert result['clips'][0]['crop_analysis'] is None
    assert len(calls)==expected_calls-1


def test_run_accepts_explicit_subset_without_adding_event_prose_to_model(source,tmp_path):
    index,manifest,_=source
    runner=video_runner(clip_answer(False))
    result=case.inspect_case(index,'case-01',[manifest],tmp_path/'run',selected_event_ids=['event-01'],video_runner=runner)
    assert result['plan']['selected_event_ids']==['event-01']
    prompt=runner.call_args.kwargs['prompt_override']
    assert 'event-01' not in prompt and 'case-01' not in prompt and 'SECRET_GOLD' not in prompt


def test_bad_json_preserved_without_retry_or_frame_call(source,tmp_path):
    index,manifest,_=source
    runner=video_runner('invalid JSON');factory,calls=image_factory([])
    out=tmp_path/'run'
    with pytest.raises(ValueError):case.inspect_case(index,'case-01',[manifest],out,video_runner=runner,image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert result['status']=='incomplete'
    assert result['run']['generation_slots_started']==1
    assert result['run']['reported_tokens']==10
    assert (out/'clip-001/video/analysis.md').read_text()=='invalid JSON'
    assert not calls and runner.call_count==1


def test_frame_failure_keeps_known_usage_and_unknown_usage_explicit(source,tmp_path):
    index,manifest,_=source
    factory,calls=image_factory([RuntimeError('Private provider failure')])
    out=tmp_path/'run'
    with pytest.raises(RuntimeError):case.inspect_case(index,'case-01',[manifest],out,video_runner=video_runner(),image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert result['status']=='incomplete'
    assert result['run']['reported_tokens']==10 and not result['run']['usage_complete']
    assert len(calls)==1 and result['run']['generation_slots_started']==2
    assert 'Private provider failure' not in (out/'case-analysis.json').read_text()
    assert (out/'clip-001/frames-model/model-calls.jsonl').exists()


def test_invalid_region_does_not_trigger_crop_request(source,tmp_path):
    index,manifest,_=source
    answer=frame_answer();answer['frames'][1]['region']['box_2d']=[0,0,1001,500]
    factory,calls=image_factory([answer]);out=tmp_path/'run'
    with pytest.raises(ValueError):case.inspect_case(index,'case-01',[manifest],out,video_runner=video_runner(),image_client_factory=factory)
    assert len(calls)==1
    assert not (out/'clip-001/crop-model').exists()


def test_existing_run_never_reused(source,tmp_path):
    index,manifest,_=source
    out=tmp_path/'existing';out.mkdir();(out/'original').write_text('keep')
    runner=video_runner()
    with pytest.raises(ValueError,match='already exists'):
        case.inspect_case(index,'case-01',[manifest],out,video_runner=runner)
    assert (out/'original').read_text()=='keep'
    runner.assert_not_called()


def test_trace_recording_error_prevents_completed_claim_or_crop_call(source,tmp_path,monkeypatch):
    index,manifest,_=source
    factory,calls=image_factory([frame_answer()]);out=tmp_path/'run'
    def fail_record(*args):
        raise OSError('Simulated full ledger storage')
    monkeypatch.setattr(case.ModelLedger,'_write',fail_record)
    with pytest.warns(RuntimeWarning,match='recording failed'), pytest.raises(ValueError,match='recording failed'):
        case.inspect_case(index,'case-01',[manifest],out,video_runner=video_runner(),image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert result['status']=='incomplete' and len(calls)==1
    assert result['clips'][0]['stages'][1]['recording_errors']==1
    assert result['run']['reported_tokens']==15
    assert not (out/'clip-001/crop-model').exists()


def test_schema_rejects_unordered_or_outside_times_and_inconsistent_boxes():
    valid=clip_answer()
    for times in [[1,.2],[.2,.2],[.2,2],[.2,float('nan')]]:
        answer=copy.deepcopy(valid)
        for frame,t in zip(answer['keyframes'],times):frame['clip_seconds']=t
        with pytest.raises(ValueError):case.validate_clip(json.dumps(answer),2)
    answer=frame_answer();answer['frames'][1]['manual_action_visible']=False
    with pytest.raises(ValueError):case.validate_frames(json.dumps(answer),2)
    answer=frame_answer();answer['frames'].reverse()
    with pytest.raises(ValueError):case.validate_frames(json.dumps(answer),2)


def test_only_box_integer_strings_are_normalized_and_recorded():
    answer=frame_answer()
    answer['frames'][1]['region']['box_2d']=['0','0','500','1000']
    raw=json.dumps(answer)
    value,repairs=case.normalize_frame_coordinates(raw)
    assert value['frames'][1]['region']['box_2d']==[0,0,500,1000]
    assert len(repairs)==4 and repairs[2]['raw_value']=='500' and repairs[2]['numeric_value']==500
    assert case.validate_frames(raw,2)['frames'][1]['region']['box_2d']==[0,0,500,1000]
    assert json.loads(raw)['frames'][1]['region']['box_2d'][2]=='500'
    answer['frames'][1]['visible_staff_count']='2'
    with pytest.raises(ValueError):case.validate_frames(json.dumps(answer),2)


@pytest.mark.parametrize('value',['+500','-0','0500','500.0','5e2',' 500','500 ','NaN','Infinity','1001','١٢٣'])
def test_box_format_normalizer_rejects_ambiguous_or_outside_strings(value):
    answer=frame_answer();answer['frames'][1]['region']['box_2d'][2]=value
    with pytest.raises(ValueError):case.validate_frames(json.dumps(answer),2)


def make_legacy_format_failure(source,tmp_path,monkeypatch):
    index,manifest,_=source
    answer=frame_answer();answer['frames'][1]['region']['box_2d'][2]='500'
    factory,calls=image_factory([answer]);out=tmp_path/'original'
    with monkeypatch.context() as patch:
        patch.setattr(case,'validate_frames',lambda raw,count:case.FrameAnalysis.model_validate_json(raw).model_dump(mode='json'))
        with pytest.raises(ValueError):
            case.inspect_case(index,'case-01',[manifest],out,video_runner=video_runner(),image_client_factory=factory)
    assert len(calls)==1
    return out


def test_explicit_recovery_replays_responses_and_only_calls_missing_crop(source,tmp_path,monkeypatch):
    original=make_legacy_format_failure(source,tmp_path,monkeypatch)
    before={str(p.relative_to(original)):sha256_file(p) for p in original.rglob('*') if p.is_file()}
    factory,calls=image_factory([crop_answer()])
    out=tmp_path/'recovery'
    result=case.recover_frame_coordinate_format(original,out,image_client_factory=factory)
    assert result['status']=='completed' and len(calls)==1
    assert result['run']['reported_tokens']==20 and result['run']['generation_slots_started']==3
    assert result['recovery']['prior_reported_tokens']==15
    assert result['recovery']['new_reported_tokens']==5 and result['recovery']['new_generation_requests']==1
    assert result['recovery']['format_repairs']==[{'path':'frames.1.region.box_2d.2','raw_value':'500','numeric_value':500}]
    assert result['clips'][0]['stages'][1]['original_validation_status']=='failed'
    assert result['clips'][0]['stages'][2]['origin']=='new_provider_request'
    for path,digest in before.items():
        assert sha256_file(original/path)==digest
        assert sha256_file(out/'prior-run'/path)==digest
    assert json.loads((original/'case-analysis.json').read_text())['status']=='incomplete'
    assert 'VIDEO_EXPECTATION_NOT_IN_FRAME_PROMPT' not in calls[0]['contents'][0].parts[0].text
    assert result['clips'][0]['crop_status']=='completed'


def test_recovery_rejects_other_failure_without_call_or_output(source,tmp_path,monkeypatch):
    original=make_legacy_format_failure(source,tmp_path,monkeypatch)
    file=original/'clip-001/frames-model/response.txt'
    answer=json.loads(file.read_text());answer['frames'][1]['region']['box_2d'][2]='5e2'
    file.write_text(json.dumps(answer))
    factory,calls=image_factory([]);out=tmp_path/'recovery'
    with pytest.raises(ValueError):case.recover_frame_coordinate_format(original,out,image_client_factory=factory)
    assert not calls and not out.exists()


def test_failed_remaining_crop_preserves_prior_usage_and_original(source,tmp_path,monkeypatch):
    original=make_legacy_format_failure(source,tmp_path,monkeypatch)
    digest=sha256_file(original/'case-analysis.json')
    factory,calls=image_factory([RuntimeError('New crop failed')]);out=tmp_path/'recovery'
    with pytest.raises(RuntimeError):case.recover_frame_coordinate_format(original,out,image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert len(calls)==1 and result['status']=='incomplete'
    assert result['run']['reported_tokens']==15 and result['run']['usage_complete'] is False
    assert result['recovery']['new_generation_requests']==1 and result['recovery']['new_usage_complete'] is False
    assert sha256_file(original/'case-analysis.json')==digest


def key_typo_answer():
    answer=clip_answer()
    answer[' observations']=answer.pop('observations')
    return answer


@pytest.mark.parametrize('change', ['collision','different_key','missing','extra','bad_time','duplicate'])
def test_clip_key_repair_rejects_every_other_defect(change):
    value=key_typo_answer()
    if change=='collision':value['observations']=value[' observations']
    if change=='different_key':value['observations ']=value.pop(' observations')
    if change=='missing':value.pop('continuity_limits')
    if change=='extra':value['extra']='unexpected'
    if change=='bad_time':value[' observations'][0]['end_seconds']=3
    raw=json.dumps(value)
    if change=='duplicate':raw=raw[:-1]+',"keyframes":[]}'
    with pytest.raises(ValueError):case.repair_clip_observations_key(raw,2)


def test_clip_key_recovery_reuses_video_and_only_calls_unstarted_images(source,tmp_path):
    index,manifest,_=source
    factory,calls=image_factory([]);original=tmp_path/'original'
    raw=json.dumps(key_typo_answer())
    with pytest.raises(ValueError):
        case.inspect_case(index,'case-01',[manifest],original,video_runner=video_runner(raw),image_client_factory=factory)
    before={str(p.relative_to(original)):sha256_file(p) for p in original.rglob('*') if p.is_file()}
    assert not calls
    factory,calls=image_factory([frame_answer(),crop_answer()]);out=tmp_path/'recovery'
    result=case.recover_clip_key_format(original,out,image_client_factory=factory)
    assert result['status']=='completed' and len(calls)==2
    assert result['run']['generation_slots_started']==3 and result['run']['reported_tokens']==20
    assert result['recovery']['prior_reported_tokens']==10 and result['recovery']['new_reported_tokens']==10
    assert result['recovery']['new_generation_requests']==2
    assert result['recovery']['format_repairs']==[{'path':'$[" observations"]','raw_value':' observations','normalized_value':'observations'}]
    assert result['clips'][0]['stages'][0]['origin']=='saved_response_replay'
    assert result['clips'][0]['stages'][0]['original_validation_status']=='failed'
    assert result['clips'][0]['stages'][1]['origin']=='new_provider_request'
    assert (out/'clip-001/video/analysis.original.md').read_text()==raw
    assert case.validate_clip((out/'clip-001/video/analysis.md').read_text(),2)==clip_answer()
    for path,digest in before.items():
        assert sha256_file(original/path)==digest
        assert sha256_file(out/'prior-run'/path)==digest
    assert 'VIDEO_EXPECTATION_NOT_IN_FRAME_PROMPT' not in calls[0]['contents'][0].parts[0].text


def test_clip_key_recovery_preserves_failed_new_call_and_prior_usage(source,tmp_path):
    index,manifest,_=source
    factory,_=image_factory([]);original=tmp_path/'original'
    with pytest.raises(ValueError):
        case.inspect_case(index,'case-01',[manifest],original,video_runner=video_runner(key_typo_answer()),image_client_factory=factory)
    factory,calls=image_factory([RuntimeError('New frame call failed')]);out=tmp_path/'recovery'
    with pytest.raises(RuntimeError):case.recover_clip_key_format(original,out,image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert result['status']=='incomplete' and len(calls)==1
    assert result['run']['generation_slots_started']==2 and result['run']['reported_tokens']==10
    assert result['run']['usage_complete'] is False
    assert result['recovery']['new_generation_requests']==1 and result['recovery']['new_reported_tokens']==0


def test_clip_recovery_local_copy_failure_does_not_erase_prior_usage(source,tmp_path,monkeypatch):
    index,manifest,_=source
    factory,_=image_factory([]);original=tmp_path/'original'
    with pytest.raises(ValueError):
        case.inspect_case(index,'case-01',[manifest],original,video_runner=video_runner(key_typo_answer()),image_client_factory=factory)
    factory,calls=image_factory([]);out=tmp_path/'recovery'
    monkeypatch.setattr(case.shutil,'copytree',Mock(side_effect=OSError('Local copy failed')))
    with pytest.raises(OSError):case.recover_clip_key_format(original,out,image_client_factory=factory)
    result=json.loads((out/'case-analysis.json').read_text())
    assert not calls and result['status']=='incomplete'
    assert result['run']['reported_tokens']==10 and result['run']['usage_complete'] is True
    assert result['recovery']['new_generation_requests']==0 and result['recovery']['new_reported_tokens']==0
