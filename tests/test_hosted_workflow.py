"""No-provider tests for persisted dependency scheduling and private evidence."""
import hashlib
import json
from types import SimpleNamespace

import pytest
from google.genai import types

from api.handler import create_app
from scripts.hosted_workflow import select_clips
from test_hosted_api import MemoryStore, ORIGIN, reserve, job_call


def index():
    return {'summary':'Observed scenes.', 'recording_structure':'A recording.', 'patient_threads':[],
        'chapters':[{'id':'chapter-1','start_seconds':0.,'end_seconds':40.,'title':'Recording',
                     'summary':'Visible actions.', 'thread_ids':[]}],
        'events':[{'id':f'event-{n}', 'start_seconds':float(n*10+1), 'end_seconds':float(n*10+5),
                   'thread_id':None, 'category':'discussion', 'evidence_type':'visible',
                   'summary':'A visible action.', 'uncertainty':'Not a diagnosis.'} for n in range(4)],
        'unresolved_questions':[], 'limitations':['Model proposals only.']}


def clip_result():
    return {'observations':[{'start_seconds':0.,'end_seconds':3.,'view':'care_scene',
        'visible_actions':['A hand moves.'],'audible_or_narrated':[], 'on_screen_text':[],
        'visible_staff_count':None,'staff_count_basis':'Not established.','uncertainty':'Off-screen context unknown.'}],
        'continuity_limits':['One clip only.'], 'keyframes':[{'clip_seconds':1.,'visible_reason':'Manual action.'}]}


def frame_result(crop=True):
    return {'frames':[{'frame_index':0,'visible_description':'A hand is visible.',
        'manual_action_visible':crop,'visible_staff_count':None,'uncertainty':'Still image only.',
        'region':{'box_2d':[0.,0.,500.,500.],'visible_reason':'Hand detail.'} if crop else None}]}


class Store(MemoryStore):
    def paths(self, prefix):
        return [key for key in [*self.records,*self.files] if key.startswith(prefix)]

    def put_file(self, path, source, content_type):
        if path in self.files:
            raise ValueError('Would overwrite')
        self.files[path] = source.read_bytes()

    def read_range(self, path, start, end):
        return self.files[path][start:end+1]


class Media:
    @staticmethod
    def validate_source(path):
        return {'duration_seconds':40}

    @staticmethod
    def output(target, data, **fields):
        target.write_bytes(data)
        return {'sha256':hashlib.sha256(data).hexdigest(), 'size_bytes':len(data), **fields}

    def clip(self, source, target, start, end):
        return self.output(target, b'clip'+str(start).encode(), mime_type='video/mp4',
                           source_start_seconds=start, source_end_seconds=end)

    def frame(self, source, target, seconds, end):
        return self.output(target, b'frame'+str(seconds).encode(), mime_type='image/png',
                           source_seconds=seconds, requested_source_seconds=seconds, width=10,height=10)

    def crop(self, source, target, box):
        return self.output(target, b'crop', mime_type='image/png',box_2d=box,pixel_xyxy=[0,0,5,5],width=5,height=5)


class Provider:
    def __init__(self):
        self.calls, self.running, self.max_running, self.deleted, self.uploads = {}, set(), 0, [], 0
        self.image_attempts = 0
        self.fail_kind, self.no_crop, self.invalid_index = None, False, False
        self.files = SimpleNamespace(upload=self.upload,get=lambda **_:SimpleNamespace(state='ACTIVE',uri='https://generativelanguage.googleapis.com/files/test'),delete=self.file_delete)
        self.models = SimpleNamespace(count_tokens=lambda **_:SimpleNamespace(total_tokens=25), generate_content=self.generate)
        self.interactions = SimpleNamespace(create=self.create,get=self.get,delete=self.delete,cancel=self.cancel)

    def upload(self, **_):
        self.uploads += 1
        return SimpleNamespace(name=f'files/source-{self.uploads}')

    def create(self, **request):
        prompt = request['input'][-1]['text']
        kind = ('whole_video' if 'Inspect this entire recording' in prompt else
                'clip' if 'Inspect the entire supplied' in prompt else
                'frames' if 'actual decoded video frames independently' in prompt else 'crop')
        assert kind in {'whole_video', 'clip'}, 'Argon Interactions rejects images'
        assert request['generation_config']['thinking_level'] == 'high'
        assert request['generation_config']['max_output_tokens'] == (32768 if kind in ('whole_video','clip') else 8192)
        assert request['background'] is True and request['store'] is True
        if kind == self.fail_kind:
            raise TimeoutError('Secret provider URL should never leave server')
        number = f'interaction-{len(self.calls)}'
        self.calls[number] = (kind,request)
        self.running.add(number)
        self.max_running = max(self.max_running,len(self.running))
        return SimpleNamespace(id=number)

    def generate(self, *, model, contents, config):
        self.image_attempts += 1
        prompt = contents[0].parts[-1].text
        kind = 'frames' if 'actual decoded video frames independently' in prompt else 'crop'
        assert model == 'gemini-4-argon'
        assert config.thinking_config.thinking_level == 'HIGH'
        assert config.media_resolution == 'MEDIA_RESOLUTION_HIGH'
        assert config.max_output_tokens == 8192 and config.automatic_continuation is False
        assert config.http_options.timeout == 60000 and config.http_options.retry_options.attempts == 1
        assert config.response_mime_type == 'application/json'
        assert all(part.inline_data is not None for part in contents[0].parts[:-1])
        if kind == self.fail_kind:
            raise TimeoutError('Secret provider URL should never leave server')
        data = frame_result(not self.no_crop) if kind == 'frames' else {
            'visible_description':'Hand detail.','added_visible_detail':['Visible fingers.'],
            'not_established':['Motion.'],'same_frame_consistency':'Same source frame.'}
        self.calls[f'image-{len(self.calls)}'] = (kind, {'input':[{'type':'text','text':prompt}]})
        self.max_running = max(self.max_running, len(self.running)+1)
        return types.GenerateContentResponse(model_version=model,
            candidates=[types.Candidate(finish_reason='STOP', content=types.Content(role='model',
                parts=[types.Part(text=json.dumps(data))]))],
            usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=100))

    def get(self, id, **_):
        kind,_ = self.calls[id]
        data = {'whole_video':index(), 'clip':clip_result(), 'frames':frame_result(not self.no_crop),
                'crop':{'visible_description':'Hand detail.','added_visible_detail':['Visible fingers.'],
                        'not_established':['Motion.'],'same_frame_consistency':'Same source frame.'}}[kind]
        if kind == 'whole_video' and self.invalid_index:
            data['events'][0]['end_seconds'] = 1000.
        self.running.discard(id)
        return {'id':id,'status':'completed','model':'gemini-4-argon','usage':{'total_tokens':100},
                'steps':[{'type':'model_output','content':[{'type':'text','text':json.dumps(data)}]},
                         {'type':'processing_call','signature':'PRIVATE_SIGNATURE'}]}

    def cancel(self, id, **_):
        self.running.discard(id)
        return {'id':id,'status':'cancelled','usage':{'total_tokens':20}}

    def delete(self, id, **_):
        self.deleted.append(id)

    def file_delete(self, name, **_):
        self.deleted.append(name)

    def close(self):
        pass


@pytest.fixture
def setup_flow():
    store, provider = Store(), Provider()
    app = create_app(store=store,client_factory=lambda:provider,workflow_media=Media(),
        inspector=lambda _: {'duration_seconds':40.,'has_audio':True},
        config={'TESTING':True,'SECRET':'test-secret-at-least-32-characters','ACCESS':'private-code'})
    client = app.test_client()
    def call(method,path,**kwargs):
        return client.open(path,method=method,base_url=ORIGIN,
                           headers={'Origin':ORIGIN,**kwargs.pop('headers',{})},**kwargs)
    assert call('POST','/api/hosted/session',json={'access_code':'private-code'}).status_code == 200
    job = reserve(call,store,workflow='parallel_inspection')
    assert job_call(call,job,'POST','/start').status_code == 202
    return app,client,call,store,provider,job


def finish(setup, count=100):
    _,_,call,_,_,job = setup
    for _ in range(count):
        response = job_call(call,job)
        assert response.status_code == 200, response.json
        data=response.json
        if data['released'] or data['recovery_required']:
            return data
    pytest.fail('Workflow did not reach a durable final state')


def test_full_graph_parallelism_usage_and_source_retention(setup_flow):
    _,_,call,store,provider,job=setup_flow
    result = finish(setup_flow)
    assert result['status']=='completed'
    assert len(result['tasks'])==13  # Whole +4clips +4frames +4crops
    assert provider.max_running==2
    assert result['progress']=={'completed_tasks':13,'total_tasks':13,'active_tasks':0,'max_active_tasks':2}
    assert result['usage']=={'reported_total_tokens':1300,'generation_attempts':13,'usage_complete':True,'invoice_cost':None}
    assert result['protocol']['output_limit']=={'whole_video':32768,'clip':32768,'frames':8192,'crop':8192}
    assert len(result['artifacts'])==12 and result['media_retained']
    assert len(provider.deleted)==10  # Five video Interactions +five video Files; images are synchronous.
    assert job['upload_path'] in store.files
    assert 'PRIVATE_SIGNATURE' not in json.dumps(result)
    assert 'generativelanguage.googleapis' not in json.dumps(result)
    assert 'blob_path' not in json.dumps(result)
    # Same persisted state resumes with no new calls, including after app recreation.
    for _ in range(3):
        assert job_call(call,job).json['status']=='completed'
    assert len(provider.calls)==13
    deleted=job_call(call,job,'DELETE').json
    assert deleted['status']=='completed'  # Do not rewrite the saved run as cancelled.
    assert not deleted['media_retained'] and not store.files


def test_no_region_means_no_crop_and_no_forced_retry(setup_flow):
    setup_flow[4].no_crop=True
    result=finish(setup_flow)
    assert result['status']=='completed'
    assert len(result['tasks'])==9 and not any(a['kind']=='crop' for a in result['artifacts'])


def test_invalid_first_pass_does_not_make_clips(setup_flow):
    setup_flow[4].invalid_index=True
    result=finish(setup_flow)
    assert result['status']=='incomplete' and len(result['tasks'])==1
    assert not result['artifacts'] and len(setup_flow[4].calls)==1


def test_unknown_submission_stops_new_billing_and_blocks_cancel(setup_flow):
    _,_,call,store,provider,job=setup_flow
    provider.fail_kind='clip'
    result=finish(setup_flow)
    assert result['recovery_required'] and not result['released']
    for _ in range(3):
        assert job_call(call,job).json['recovery_required']
    assert len(provider.calls)==1
    assert job_call(call,job,'DELETE').status_code==409
    assert job['upload_path'] in store.files
    assert 'Secret provider' not in json.dumps(result)


def test_concurrent_provider_resource_retention_until_all_finished(setup_flow):
    _,_,call,store,provider,job=setup_flow
    for _ in range(25):
        result=job_call(call,job).json
        if result['progress']['active_tasks']==2:
            break
    assert result['progress']['active_tasks']==2
    assert provider.deleted==[] and job['upload_path'] in store.files
    assert job_call(call,job,'DELETE').status_code == 200
    assert finish(setup_flow)['released']
    assert not store.files


def test_media_owner_ranges_and_path_traversal(setup_flow):
    app,client,call,store,_,job=setup_flow
    data=finish(setup_flow)
    url=data['artifacts'][0]['media_url']
    response=call('GET',url,headers={'Range':'bytes=1-3'})
    assert response.status_code==206 and response.data==b'lip'
    assert response.headers['Content-Range'].startswith('bytes 1-3/')
    assert call('GET',url,headers={'Range':'bytes=999-1000'}).status_code==416
    assert call('GET',url,headers={'Range':'bytes=0-1,3-4'}).status_code==416
    stranger=app.test_client()
    assert stranger.get(url,base_url=ORIGIN).status_code==401
    stranger.post('/api/hosted/session',base_url=ORIGIN,headers={'Origin':ORIGIN},json={'access_code':'private-code'})
    assert stranger.get(url,base_url=ORIGIN).status_code==404
    assert call('GET',url.replace('clip-001','..')).status_code==404
    # Large video responses remain below Vercel's 4.5MB response limit.
    artifact=store.records[f"hosted/jobs/{job['job_id']}/workflow/artifacts/clip-001.json"]
    store.files[artifact['blob_path']]=b'X'*(5*1024*1024)
    artifact['size_bytes']=5*1024*1024
    response=call('GET',url,headers={'Range':'bytes=0-'})
    assert response.status_code==206 and len(response.data)==4*1024*1024
    assert response.headers['Content-Range']==f'bytes 0-{4*1024*1024-1}/{5*1024*1024}'


def test_selection_is_question_independent_bounded_and_no_overlap():
    data=index()
    data['events'].insert(1,{**data['events'][0],'id':'overlap','start_seconds':2.,'end_seconds':13.})
    selected=select_clips(data,40.)
    assert [(r['start_seconds'],r['end_seconds']) for r in selected]==[(1,5),(11,15),(21,25),(31,35)]
    assert len(selected)<=4


def test_interrupted_submission_claim_is_not_retried(setup_flow):
    _,_,call,store,provider,job=setup_flow
    path=f"hosted/jobs/{job['job_id']}/workflow/state/whole/submission-claim.json"
    store.create(path,{'at':0})
    result=job_call(call,job).json
    assert result['recovery_required'] and not provider.calls


def test_provider_success_then_state_write_failure_is_not_rejected_or_retried(setup_flow):
    _,_,call,store,provider,job=setup_flow
    original=store.create
    class PersistenceDenied(Exception):
        status_code=403
    def deny_id(path,value):
        if path.endswith('/state/whole/interaction.json'):
            raise PersistenceDenied('private storage detail')
        return original(path,value)
    store.create=deny_id
    result=job_call(call,job).json
    assert result['recovery_required'] and len(provider.calls)==1
    store.create=original
    for _ in range(3):
        assert job_call(call,job).json['recovery_required']
    assert len(provider.calls)==1 and provider.deleted==[]
    assert job_call(call,job,'DELETE').status_code==409


def test_derived_file_upload_success_then_save_failure_retains_unknown_resource(setup_flow):
    _,_,call,store,provider,job=setup_flow
    original=store.create
    class PersistenceDenied(Exception):
        status_code=403
    def deny_upload(path,value):
        if path.endswith('/state/clip-001/upload.json'):
            raise PersistenceDenied('private file path')
        return original(path,value)
    store.create=deny_upload
    result=finish(setup_flow)
    assert result['recovery_required'] and provider.uploads==2
    assert not result['released'] and provider.deleted==[]
    state=store.get(f"hosted/jobs/{job['job_id']}/workflow/state/clip-001/attention.json")
    assert state['returned_file_name']=='files/source-2'
    assert 'files/source-2' not in json.dumps(result)


def test_completed_media_delete_failure_can_be_retried_without_new_model_calls(setup_flow):
    _,_,call,store,provider,job=setup_flow
    finish(setup_flow)
    original=store.delete
    def fail_delete(path):
        if path.startswith('hosted/derived/'):
            raise TimeoutError('private Blob URL')
        return original(path)
    store.delete=fail_delete
    assert job_call(call,job,'DELETE').status_code==502
    assert job_call(call,job).status_code==502
    store.delete=original
    result=job_call(call,job).json
    assert result['released'] and not result['media_retained'] and not store.files
    assert len(provider.calls)==13


def test_poll_after_app_restart_uses_persisted_interaction_id(setup_flow):
    app,client,call,store,provider,job=setup_flow
    assert job_call(call,job).json['progress']['active_tasks']==1
    cookie=client.get_cookie('argon_session',domain='argon-hospital.vercel.app')
    restarted=create_app(store=store,client_factory=lambda:provider,workflow_media=Media(),
        inspector=lambda _: {'duration_seconds':40.,'has_audio':True},config=dict(app.config))
    other=restarted.test_client()
    other.set_cookie('argon_session',cookie.value,domain='argon-hospital.vercel.app')
    response=other.get(f"/api/hosted/jobs/{job['job_id']}",base_url=ORIGIN,
                       headers={'X-Argon-Job-Token':job['job_token']})
    assert response.status_code==200 and len(provider.calls)==1
    assert response.json['tasks'][0]['status']=='completed'


def test_optional_focus_is_only_in_whole_video_prompt(setup_flow):
    _,_,_,_,provider,_=setup_flow
    result=finish(setup_flow)
    assert result['protocol']['question_blind'] is False
    assert result['protocol']['study_scope']=='exploratory_upload; not a frozen benchmark arm'
    for kind,request in provider.calls.values():
        text=request['input'][-1]['text']
        assert ('What happens?' in text)==(kind=='whole_video')


def test_short_range_read_fails_instead_of_returning_false_content_range(setup_flow):
    _,_,call,store,_,_=setup_flow
    result=finish(setup_flow)
    store.read_range=lambda *_: b''
    response=call('GET',result['artifacts'][0]['media_url'],headers={'Range':'bytes=1-3'})
    assert response.status_code==502 and 'Content-Range' not in response.headers


def test_whole_enum_whitespace_is_disclosed_without_rewriting_content():
    from scripts.hosted_workflow import validate_whole
    data=index()
    data['events'][0].update(category=' transition',evidence_type=' visible\n',summary='  Narrative spacing stays.  ')
    original=json.dumps(data)
    parsed,repairs=validate_whole(original,40.)
    assert parsed['events'][0]['category']=='transition'
    assert parsed['events'][0]['evidence_type']=='visible'
    assert parsed['events'][0]['summary']=='  Narrative spacing stays.  '
    assert data['events'][0]['category']==' transition' and json.dumps(data)==original
    assert repairs==[
        {'path':'events.0.category','raw_value':' transition','normalized_value':'transition','rule':'trim_whitespace_around_known_enum_v1'},
        {'path':'events.0.evidence_type','raw_value':' visible\n','normalized_value':'visible','rule':'trim_whitespace_around_known_enum_v1'}]


@pytest.mark.parametrize('invalid', [' surgery ', ' TRANSITION ', 'trans ition', {'category':'transition'}])
def test_unknown_enum_is_not_repaired(invalid):
    from scripts.hosted_workflow import validate_whole
    data=index()
    data['events'][0]['category']=invalid
    with pytest.raises(ValueError): validate_whole(json.dumps(data),40.)


def test_completed_whole_task_exposes_format_repair_but_preserves_raw_provider_result(setup_flow):
    _,_,call,store,provider,job=setup_flow
    original=provider.get
    def whitespace_response(id,**kwargs):
        output=original(id,**kwargs)
        if provider.calls[id][0]=='whole_video':
            data=json.loads(output['steps'][0]['content'][0]['text'])
            data['events'][0]['category']=' discussion '
            output['steps'][0]['content'][0]['text']=json.dumps(data)
        return output
    provider.interactions.get=whitespace_response
    result=finish(setup_flow)
    whole=next(t for t in result['tasks'] if t['id']=='whole')
    assert whole['format_repairs'][0]['raw_value']==' discussion '
    assert whole['result']['events'][0]['category']=='discussion'
    saved=store.get(f"hosted/jobs/{job['job_id']}/workflow/state/whole/provider-result.json")
    assert json.loads(saved['output_text'])['events'][0]['category']==' discussion '


@pytest.mark.parametrize('already_completed', [False, True])
def test_unknown_peer_does_not_prevent_known_cancellation(setup_flow, already_completed):
    _,_,call,store,provider,job=setup_flow
    original_create=provider.interactions.create
    attempts, cancelled = [], []
    def create(**request):
        attempts.append(request)
        if len(attempts)==3:
            raise TimeoutError('Second clip submission outcome unknown')
        return original_create(**request)
    def cancel(id, **kwargs):
        cancelled.append(id)
        return provider.get(id) if already_completed else provider.cancel(id, **kwargs)
    provider.interactions.create=create
    provider.interactions.cancel=cancel
    before=finish(setup_flow)
    assert before['recovery_required'] and provider.running=={'interaction-1'}
    assert job_call(call,job,'DELETE').status_code==409
    assert cancelled==['interaction-1'] and not provider.running
    final=store.get(f"hosted/jobs/{job['job_id']}/workflow/state/clip-001/final.json")
    assert final['status']==('completed' if already_completed else 'cancelled')
    assert final['usage']['total_tokens']==(100 if already_completed else 20)
    if already_completed:
        assert final['parsed']==clip_result()
    for _ in range(3):
        after=job_call(call,job).json
        assert after['recovery_required'] and not after['released']
    assert len(attempts)==3 and cancelled==['interaction-1']
    assert not any(task['kind']=='frames' for task in after['tasks'])
    assert all(task['status']=='cancelled' for task in after['tasks'] if task['id'] in {'clip-003','clip-004'})
    assert provider.deleted==[] and job['upload_path'] in store.files
    assert reserve(call,store,request_id='blocked-request').status_code==409


def test_pending_cancel_stops_new_generations_until_confirmation(setup_flow):
    _,_,call,store,provider,job=setup_flow
    for _ in range(25):
        state=job_call(call,job).json
        if state['progress']['active_tasks']==2:
            break
    original=provider.cancel
    pending=True
    calls=[]
    def cancel(id, **kwargs):
        calls.append(id)
        return {'id':id,'status':'in_progress'} if pending else original(id, **kwargs)
    provider.interactions.cancel=cancel
    generations=len(provider.calls)
    assert job_call(call,job,'DELETE').status_code==409
    assert len(calls)==2  # Both known peers were asked to stop.
    pending=False
    result=finish(setup_flow)
    assert result['status']=='cancelled' and result['released']
    assert len(provider.calls)==generations and not provider.running
    assert not result['media_retained'] and not store.files


def test_completed_parent_is_preparing_until_children_or_terminal_are_persisted(setup_flow):
    _,_,call,store,_,job=setup_flow
    assert job_call(call,job).json['progress']['active_tasks']==1
    parent_done=job_call(call,job).json
    assert len(parent_done['tasks'])==1 and parent_done['tasks'][0]['status']=='completed'
    assert parent_done['stage']=='preparing_next_stage'
    assert parent_done['status']=='preparing_next_stage' and not parent_done['released']
    assert store.get(f"hosted/jobs/{job['job_id']}/terminal.json") is None
    children=job_call(call,job).json
    assert len(children['tasks'])==5 and children['stage']=='clips'
    for _ in range(100):
        result=job_call(call,job).json
        terminal=store.get(f"hosted/jobs/{job['job_id']}/terminal.json")
        if result['stage']=='finished':
            assert terminal is not None
            assert terminal['result']['stage']=='finished'
        if result['released']:
            break
    assert result['released'] and result['status']=='completed'


def test_image_route_records_hashes_usage_and_no_interaction_resource(setup_flow):
    _,_,_,store,provider,job=setup_flow
    result=finish(setup_flow)
    images=[task for task in result['tasks'] if task['kind'] in {'frames','crop'}]
    assert len(images)==8 and provider.image_attempts==8
    assert result['protocol']['video_api']=='background_interactions'
    assert result['protocol']['image_api']=='generate_content'
    for task in images:
        assert task['settings']['api_route']=='generate_content'
        assert task['settings']['automatic_continuation'] is False
        assert task['usage']['total_tokens']==100
        assert all(len(row['sha256'])==64 and 'data' not in row for row in task['image_inputs'])
        path=f"hosted/jobs/{job['job_id']}/workflow/state/{task['id']}/"
        assert store.get(path+'interaction.json') is None
        saved=store.get(path+'provider-result.json')
        assert saved['provider_response']['usage_metadata']['total_token_count']==100
        assert saved['model_returned']=='gemini-4-argon'


def test_unknown_image_request_is_not_retried_or_released(setup_flow):
    _,_,call,store,provider,job=setup_flow
    provider.fail_kind='frames'
    result=finish(setup_flow)
    assert result['recovery_required'] and not result['released']
    assert provider.image_attempts==1
    for _ in range(3):
        assert job_call(call,job).json['recovery_required']
    assert provider.image_attempts==1 and provider.deleted==[]
    assert job_call(call,job,'DELETE').status_code==409
    assert job['upload_path'] in store.files


def test_image_response_then_persistence_failure_retains_response_without_retry(setup_flow):
    _,_,call,store,provider,job=setup_flow
    original=store.create
    class PersistenceDenied(Exception):
        status_code=403
    def deny_response(path,value):
        if path.endswith('/state/frames-clip-001/provider-result.json'):
            raise PersistenceDenied('private storage path')
        return original(path,value)
    store.create=deny_response
    result=finish(setup_flow)
    assert result['recovery_required'] and not result['released']
    saved=store.get(f"hosted/jobs/{job['job_id']}/workflow/state/frames-clip-001/attention.json")
    assert saved['returned_provider_result']['usage']['total_tokens']==100
    assert saved['returned_provider_result']['status']=='completed'
    store.create=original
    for _ in range(3):
        assert job_call(call,job).json['recovery_required']
    assert provider.image_attempts==1 and provider.deleted==[]
    assert 'returned_provider_result' not in json.dumps(result)


def test_incomplete_generate_content_retains_reported_usage():
    from scripts.hosted_workflow import image_result
    response=types.GenerateContentResponse(model_version='gemini-4-argon',
        candidates=[types.Candidate(finish_reason='MAX_TOKENS',
            content=types.Content(parts=[types.Part(text='{"frames":')]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=250))
    result=image_result(response)
    assert result['status']=='incomplete' and result['usage']['total_tokens']==250
    assert result['output_text']=='{"frames":'
    assert result['provider_response']['candidates'][0]['finish_reason']=='MAX_TOKENS'


def test_agentic_video_large_static_estimate_is_advisory_and_submits_once(setup_flow):
    _, _, call, _, provider, job = setup_flow
    from scripts.hosted_workflow import CONTEXT_TOKENS
    provider.models.count_tokens = lambda **kwargs: SimpleNamespace(total_tokens=(
        CONTEXT_TOKENS + 1 if any(part.file_data is not None for part in kwargs['contents']) else 25))
    result = finish(setup_flow)
    assert result['status'] == 'completed'
    videos = [task for task in result['tasks'] if task['kind'] in {'whole_video', 'clip'}]
    assert len(videos) == 5
    for task in videos:
        assert task['token_preflight']['input_tokens'] == CONTEXT_TOKENS + 1
        assert task['token_preflight']['enforced'] is False
        assert 'does not measure Interactions' in task['token_preflight']['reason']
    assert result['protocol']['version'] == 3
    assert len(provider.calls) == 13
    for _ in range(3):
        assert job_call(call, job).json['status'] == 'completed'
    assert len(provider.calls) == 13  # Polling never resubmits the large video.


def test_image_static_context_guard_still_prevents_generation(setup_flow):
    _, _, _, _, provider, _ = setup_flow
    from scripts.hosted_workflow import CONTEXT_TOKENS
    provider.models.count_tokens = lambda **kwargs: SimpleNamespace(total_tokens=(
        25 if any(part.file_data is not None for part in kwargs['contents']) else CONTEXT_TOKENS))
    result = finish(setup_flow)
    assert result['status'] == 'incomplete'
    frames = [task for task in result['tasks'] if task['kind'] == 'frames']
    assert len(frames) == 4
    assert all(task['status'] == 'budget_exceeded' for task in frames)
    assert all(task['token_preflight']['enforced'] is True for task in frames)
    assert provider.image_attempts == 0
    assert len(provider.calls) == 5


def test_video_estimator_failure_is_recorded_without_blocking_agentic_route(setup_flow):
    _, _, _, _, provider, _ = setup_flow

    def measure(**kwargs):
        if any(part.file_data is not None for part in kwargs['contents']):
            raise TimeoutError('private estimator details must not escape')
        return SimpleNamespace(total_tokens=25)

    provider.models.count_tokens = measure
    result = finish(setup_flow)
    assert result['status'] == 'completed' and len(provider.calls) == 13
    for task in result['tasks']:
        if task['kind'] in {'whole_video', 'clip'}:
            assert task['token_preflight']['input_tokens'] is None
            assert task['token_preflight']['measurement_error'] == {'class': 'TimeoutError', 'status': None}
            assert task['token_preflight']['enforced'] is False
    assert 'private estimator details' not in json.dumps(result)


def test_image_estimator_failure_stops_that_generation(setup_flow):
    _, _, _, _, provider, _ = setup_flow

    def measure(**kwargs):
        return SimpleNamespace(total_tokens=(
            25 if any(part.file_data is not None for part in kwargs['contents']) else None))

    provider.models.count_tokens = measure
    result = finish(setup_flow)
    frames = [task for task in result['tasks'] if task['kind'] == 'frames']
    assert result['status'] == 'incomplete' and len(frames) == 4
    assert all(task['status'] == 'failed' and task['token_preflight']['enforced'] for task in frames)
    assert provider.image_attempts == 0 and len(provider.calls) == 5
