"""Real decoded synthetic pixels, fake provider calls; no network or billing."""
import copy
import json
import subprocess
import threading
import time
from types import SimpleNamespace

from google.genai import types
from imageio_ffmpeg import get_ffmpeg_exe
import pytest

from scripts import parallel_inspection as flow
from scripts.prepare_video import sha256_file
from scripts.video_evidence import extract_evidence


@pytest.fixture
def sources(tmp_path):
    video=tmp_path/'input.mp4'
    subprocess.run([get_ffmpeg_exe(),'-v','error','-f','lavfi','-i','testsrc=size=64x48:rate=10:duration=2',
        '-c:v','libx264','-pix_fmt','yuv444p',str(video)],check=True,capture_output=True)
    events=[{'id':f'event-{i}','start_seconds':start,'end_seconds':start+2,'thread_id':'case-01',
        'category':'procedure','evidence_type':'visible','summary':'SECRET_EXPECTED_ANSWER','uncertainty':'Synthetic.'}
        for i,start in enumerate([100,200])]
    data={'source':{'url':'https://example.test/video','duration_seconds':1000},
      'analysis':{'summary':'SECRET_EXPECTED_ANSWER','recording_structure':'Fixture.',
        'patient_threads':[{'id':'case-01','label':'SECRET_EXPECTED_ANSWER','summary':'Fixture.','continuity_basis':'Fixture.'}],
        'chapters':[{'id':'chapter-01','title':'Fixture.','start_seconds':0,'end_seconds':1000,'summary':'Fixture.','thread_ids':['case-01']}],
        'events':events,'unresolved_questions':[],'limitations':['Synthetic.']},'run':{'usage':{'total_tokens':111}}}
    index=tmp_path/'index.json';index.write_text(json.dumps(data))
    manifests=[]
    for i,start in enumerate([100,200]):
        path=tmp_path/f'acquisition-{i}.json'
        path.write_text(json.dumps({'status':'completed','source_url':data['source']['url'],'first_pass_sha256':sha256_file(index),
            'requested_source_interval':{'start_seconds':start,'end_seconds':start+2},
            'source_seconds_equals_excerpt_seconds_plus':start,
            'first_source_frame':{'decoded_source_seconds':start,'width':64,'height':48},
            'first_encoded_frame':{'decoded_source_seconds':0,'width':64,'height':48},
            'excerpt':{'path':video.name,'sha256':sha256_file(video),'duration_seconds':2,'has_audio':False},'derivative':'Synthetic fixture.'}))
        manifests.append(path)
    return index,manifests,video


def clip_answer(count=4):
    return {'observations':[{'start_seconds':0,'end_seconds':2,'view':'unclear','visible_actions':['Synthetic pattern.'],
        'audible_or_narrated':[],'on_screen_text':[],'visible_staff_count':None,'staff_count_basis':'No staff.',
        'uncertainty':'Fixture only.'}],'continuity_limits':['Synthetic footage.'],
        'keyframes':[{'clip_seconds':t,'visible_reason':'VIDEO_CLAIM_NOT_IN_IMAGE_PROMPT'} for t in [.1,.5,1,1.5][:count]]}


class Provider:
    def __init__(self,*,regions=True,fail_first_video=False,fail_crops=False,count=4,string_coordinates=False):
        self.lock=threading.Lock();self.active=0;self.peak=0;self.calls=[]
        self.regions=regions;self.fail_first_video=fail_first_video;self.fail_crops=fail_crops;self.count=count
        self.string_coordinates=string_coordinates
    def enter(self,role,prompt):
        with self.lock:
            self.active+=1;self.peak=max(self.peak,self.active);self.calls.append((role,prompt))
        time.sleep(.03)
    def leave(self):
        with self.lock:self.active-=1
    def video(self,video,out,**kwargs):
        assert kwargs['thinking']=='high' and kwargs['max_output_tokens']==32768
        self.enter('video',kwargs['prompt_override'])
        try:
            out.mkdir();(out/'prompt.txt').write_text(kwargs['prompt_override'])
            raw='invalid JSON' if self.fail_first_video and out.parent.name=='clip-001' else json.dumps(clip_answer(self.count))
            (out/'analysis.md').write_text(raw)
            value={'status':'completed','source':{'sha256':sha256_file(video)},'model_requested':flow.case.MODEL,
                'model_returned':flow.case.MODEL,'usage':{'total_tokens':10},'recording_errors':0,'interaction_recording_errors':[]}
            (out/'result.json').write_text(json.dumps(value));return value
        finally:self.leave()
    def client(self):
        def generate_content(**kwargs):
            assert kwargs['config'].max_output_tokens==8192
            assert kwargs['config'].thinking_config.thinking_level.value=='HIGH'
            prompt=kwargs['contents'][0].parts[0].text
            frames=prompt.startswith('Inspect these')
            self.enter('frames' if frames else 'crop',prompt)
            try:
                if not frames and self.fail_crops:raise RuntimeError('Injected crop failure')
                answer=({'frames':[{'frame_index':i,'visible_description':'Synthetic pixels.','manual_action_visible':self.regions,
                    'visible_staff_count':None,'uncertainty':'Fixture only.','region':{'box_2d':[0,0,500,500],'visible_reason':'Test area.'} if self.regions else None}
                    for i in range(len(kwargs['contents'][0].parts)-1)]} if frames else
                    {'visible_description':'Synthetic crop.','added_visible_detail':[],'not_established':['Clinical meaning.'],'same_frame_consistency':'Same pixels.'})
                if frames and self.string_coordinates:
                    for frame in answer['frames']:
                        if frame['region']:frame['region']['box_2d'][2]='500'
                return types.GenerateContentResponse(model_version=flow.case.MODEL,
                    candidates=[types.Candidate(finish_reason='STOP',content=types.Content(parts=[types.Part.from_text(text=json.dumps(answer))]))],
                    usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=3,candidates_token_count=2,total_token_count=5))
            finally:self.leave()
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content),close=lambda:None)


def run(sources,tmp_path,provider,**kwargs):
    index,manifests,_=sources
    return flow.inspect_parallel(index,'case-01',manifests,tmp_path/'run',event_ids=['event-0','event-1'],
        video_runner=provider.video,image_client_factory=provider.client,**kwargs)


def test_parallel_four_frames_four_crops_and_real_previews(sources,tmp_path):
    provider=Provider()
    result=run(sources,tmp_path,provider,workers=2)
    assert result['status']=='completed' and provider.peak==2
    assert result['run']['peak_provider_calls_in_flight']==2 and result['run']['provider_calls_in_flight']==0
    assert result['run']['generation_slots_started']==12 and result['run']['reported_tokens']==70
    assert result['run']['usage_complete'] and result['plan']['budget']['max_generation_requests']==12
    assert result['plan']['budget']['video_output_tokens']==32768
    assert all(stage['settings']['max_output_tokens']==(32768 if stage['role']=='video' else 8192)
               for clip in result['clips'] for stage in clip['stages'])
    for clip in result['clips']:
        assert len(clip['frame_checks'])==len(clip['crops'])==len(clip['media']['previews'])==4
        assert clip['media']['clip']['sha256']==sha256_file(sources[2])
        for crop in clip['crops']:
            assert crop['parent_frame_sha256']==clip['frame_checks'][crop['frame_index']]['sha256']
            assert sha256_file(tmp_path/'run'/clip['id']/crop['path'])==crop['sha256']
        for gif in clip['media']['previews']:
            assert gif['width']==64 and gif['height']==48 and gif['muted']
            assert gif['source_sha256']==clip['source_excerpt']['sha256']
            assert sha256_file(tmp_path/'run'/clip['id']/gif['path'])==gif['sha256']
    assert all('SECRET_EXPECTED_ANSWER' not in p for _,p in provider.calls)
    assert all('VIDEO_CLAIM_NOT_IN_IMAGE_PROMPT' not in p for role,p in provider.calls if role!='video')
    with pytest.raises(ValueError):run(sources,tmp_path,provider)


def test_no_regions_no_forced_crops_and_callback_cannot_break_work(sources,tmp_path):
    provider=Provider(regions=False,count=1)
    def broken(_):raise RuntimeError('Callback unavailable')
    result=run(sources,tmp_path,provider,workers=1,max_frames=1,max_crops=1,on_progress=broken)
    assert result['status']=='completed' and result['run']['generation_slots_started']==4 and provider.peak==1
    assert result['run']['callback_errors'] and all(c['crop_status']=='no_region_proposed' for c in result['clips'])


def test_numeric_coordinate_repairs_are_explicit_in_stage_trace(sources,tmp_path):
    provider=Provider(string_coordinates=True,count=1)
    result=run(sources,tmp_path,provider,max_frames=1,max_crops=0)
    assert result['status']=='completed'
    for clip in result['clips']:
        stage=next(s for s in clip['stages'] if s['role']=='frames')
        assert stage['format_repairs']==[{'path':'frames.0.region.box_2d.2','raw_value':'500','numeric_value':500}]
        raw=(tmp_path/'run'/clip['id']/'frames/response.txt').read_text()
        assert json.loads(raw)['frames'][0]['region']['box_2d'][2]=='500'


def test_failed_clip_does_not_discard_other_clip_or_usage(sources,tmp_path):
    provider=Provider(fail_first_video=True,count=0)
    result=run(sources,tmp_path,provider)
    assert result['status']=='incomplete' and result['clips'][0]['status']=='incomplete'
    assert result['clips'][1]['status']=='completed' and result['run']['reported_tokens']==20
    assert result['run']['generation_slots_started']==2 and result['run']['usage_complete']
    assert (tmp_path/'run/clip-001/video/analysis.md').read_text()=='invalid JSON'


def test_failed_crop_calls_preserve_all_stages_and_unknown_usage(sources,tmp_path):
    provider=Provider(fail_crops=True,count=1)
    result=run(sources,tmp_path,provider,max_frames=1,max_crops=1)
    assert result['status']=='incomplete' and result['run']['generation_slots_started']==6
    assert result['run']['reported_tokens']==30 and not result['run']['usage_complete']
    assert all(c['crops'][0]['status']=='failed' and c['stages'][-1]['status']=='failed' for c in result['clips'])


@pytest.mark.parametrize('config',[{'workers':0},{'workers':True},{'workers':5},{'max_frames':0},{'max_frames':5},{'max_crops':5},{'max_crops':-1}])
def test_invalid_configuration_prevents_output_and_calls(sources,tmp_path,config):
    provider=Provider()
    with pytest.raises(ValueError):run(sources,tmp_path,provider,**config)
    assert not provider.calls and not (tmp_path/'run').exists()


def test_validator_rejects_excess_frames_and_non_action_region():
    with pytest.raises(ValueError):flow.validate_clip(json.dumps(clip_answer()),2,3)
    value={'frames':[{'frame_index':0,'visible_description':'Fixture.','manual_action_visible':False,
        'visible_staff_count':None,'uncertainty':'Fixture.','region':{'box_2d':[0,0,500,500],'visible_reason':'Fixture.'}}]}
    with pytest.raises(ValueError):flow.validate_frames(json.dumps(value),1)


def test_frame_only_extraction_skips_clip_but_preserves_pixels(sources,tmp_path):
    frame=extract_evidence(sources[2],tmp_path/'frames',.1,.8,include_clip=False)
    assert frame['status']=='completed' and frame['clip_omitted'] and 'clip' not in frame
    assert not (tmp_path/'frames/clip.mp4').exists()
    with pytest.raises(ValueError):extract_evidence(sources[2],tmp_path/'bad',.1,.8,include_clip=1)


def test_timeline_policy_selects_longest_per_bin_without_semantic_answer(sources):
    index,_,_=sources;data=json.loads(index.read_text());template=data['analysis']['events'][0]
    data['analysis']['events']=[{**template,'id':f'event-{i}','start_seconds':i*100,'end_seconds':i*100+10+i} for i in range(8)]
    index.write_text(json.dumps(data))
    selected=flow.select_timeline_phases(index,'case-01')
    assert selected['event_ids']==['event-1','event-3','event-5','event-7']
    assert 'SECRET_EXPECTED_ANSWER' not in json.dumps(selected)
    changed=copy.deepcopy(data);changed['analysis']['events'][1]['summary']='Animated anatomy introduction.'
    index.write_text(json.dumps(changed))
    assert 'event-1' not in flow.select_timeline_phases(index,'case-01')['event_ids']
