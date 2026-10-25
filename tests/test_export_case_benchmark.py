import json

import pytest

from scripts.export_case_benchmark import ARMS, export, public_tools, sum_known
from scripts.prepare_video import sha256_file


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))
    return path


@pytest.fixture
def publication(tmp_path):
    run = tmp_path/'run'
    refs = write(tmp_path/'references.json', {'0':'B'})
    ref_hash = sha256_file(refs)
    question = {'id':0,'question':'What is visible?','options':{'A':'a','B':'b'}}
    plan = {'manifest_sha256':'a'*64,'manifest':{'references_sha256':ref_hash,'source':{'path':'private.mp4','url':'https://example.com/source','duration_seconds':10},'questions':[question]},
            'upstream_revision':'b'*40,'model_requested':'gemini-4-argon','limitations':['pilot']}
    write(run/'plan.json',plan)
    trials, accounting = {}, {}
    for arm, _, _ in ARMS:
        folder = run/'q0'/arm
        write(folder/'outcome.json',{'status':'completed','answer':'Answer: B','agent':{'tool_calls':[{'name':'get_case_inspection','args':{}}]}})
        (folder/'prompt.txt').write_text('Only a frozen question; no reference.')
        trials[arm]=[{'item_id':0,'raw_text':'Answer: B','is_correct':True,'usage':{'total_tokens':10}}]
        accounting[arm]={'usage':{'total_tokens':10},'elapsed_seconds':1}
    score = write(tmp_path/'score.json',{'status':'completed','manifest_sha256':'a'*64,'references_sha256':ref_hash,'trials':trials,
        'question_accounting':accounting,'build_accounting':{'usage':{'total_token_count':20}},
        'extension_accounting':{'tracer_recursive':{'preparation':{'reported_tokens':30,'usage_complete':True},'first_pass_usage_separate':{'total_tokens':40},'first_pass_prior_attempts_separate':[]}}})
    review=write(tmp_path/'review.json',{'references_sha256':ref_hash})
    paper=write(tmp_path/'paper.json',{'source':'https://example.com/paper'})
    args=(run,score,refs,review,paper,tmp_path/'published')
    return args


def test_export_complete_answers_and_separate_costs(publication, tmp_path):
    args=publication
    with pytest.raises(ValueError,match='Review'):export(*args)
    result=export(*args,reviewed=True)
    assert [r['usage'].get('total_tokens') for r in result['rows']]==[50,70,None,100]
    assert result['rows'][2]['score'] is None
    assert result['rows'][3]['questions'][0]['reference']=='B. b'
    trace=json.loads((tmp_path/'published/q0-tracer_recursive.json').read_text())
    assert trace['tool_calls'][0]['name']=='get_case_inspection'
    assert 'private.mp4' not in (tmp_path/'published/provenance.json').read_text()
    with pytest.raises(ValueError,match='new publication'):export(*args,reviewed=True)


def test_unknown_usage_is_not_zero():
    assert sum_known(10,None,20) is None
    assert sum_known(0,10)==10


def test_observable_tool_export_omits_private_fields():
    value=public_tools({'thought_signature':'opaque','api_key':'secret','response':{'path':'/Users/ali/private/source.mp4','description':'a source frame'}})
    assert 'thought_signature' not in value and 'api_key' not in value
    assert '/Users/' not in json.dumps(value)
    with pytest.raises(ValueError,match='secret'):public_tools('AIza'+'z'*35)


def test_prior_discovery_usage_is_included_and_unknown_attempt_is_not_zero(publication):
    score_path=publication[1]
    score=json.loads(score_path.read_text())
    extension=score['extension_accounting']['tracer_recursive']
    extension['first_pass_prior_attempts_separate']=[{'status':'completed','usage':{'total_tokens':7}}, {'status':'failed','usage':None}]
    write(score_path,score)
    result=export(*publication,reviewed=True)
    for index,expected in [(0,57),(1,77),(3,107)]:
        usage=result['rows'][index]['usage']
        assert usage['total_tokens'] is None and usage['accounting_complete'] is False
        assert usage['reported_component_tokens']==expected
        assert usage['prior_attempt_unknown_count']==1 and usage['prior_attempt_tokens'] is None
        assert usage['historical_attempts_complete'] is False


def test_known_prior_usage_in_total_and_recovery_is_not_double_counted(publication):
    score_path=publication[1];score=json.loads(score_path.read_text())
    extension=score['extension_accounting']['tracer_recursive']
    extension['first_pass_prior_attempts_separate']=[{'status':'completed','usage':{'total_tokens':7}}]
    extension['recovery']={'protocol':'canonical_box_integer_recovery_v1','prior_reported_tokens':25,'new_reported_tokens':5,
                           'original_status':'incomplete','provider_id':'PRIVATE_ID','format_repairs':[{'path':'frames.0.region.box_2d.2','raw_value':'696','numeric_value':696}]}
    score['build_accounting']['files_operations']=[{'response':{'name':'files/PRIVATE_ID','uri':'gs://private-bucket/name'}}]
    score['build_accounting']['path']='/Users/ali/Desktop/private recording.mp4'
    score['question_accounting']['agentic']['provider_id']='PRIVATE_ID'
    write(score_path,score)
    result=export(*publication,reviewed=True)
    assert [row['usage'].get('total_tokens') for row in result['rows']]==[57,77,None,107]
    text=(publication[-1]/'provenance.json').read_text()
    assert not any(item in text for item in ('PRIVATE_ID','private recording','files_operations','gs://'))
    public=json.loads(text)['extension_accounting']['recovery']
    assert public['original_status']=='incomplete' and public['prior_reported_tokens']==25 and public['new_reported_tokens']==5


@pytest.mark.parametrize('text',['error /Users/ali/Desktop/private recording.mp4 tail','gs://private-bucket/name','s3://bucket/name',
    'file:///private/patient.json','files/provider-file-123','interactions/provider-run-123','C:\\Users\\private\\patient.json'])
def test_private_references_are_removed_without_leaking_space_separated_tail(text):
    assert public_tools({'message':text})['message']=='[private artifact reference omitted]'


def test_secret_in_late_asset_leaves_no_partial_publication(publication):
    paper=json.loads(publication[4].read_text());paper['title']='AIza'+'z'*35;write(publication[4],paper)
    with pytest.raises(ValueError,match='secret'):
        export(*publication,reviewed=True)
    assert not publication[-1].exists()


def test_inline_trace_preserves_safe_tool_arguments_and_response(publication):
    path=publication[0]/'q0/tracer/outcome.json';outcome=json.loads(path.read_text())
    outcome['agent']['tool_calls']=[{'name':'get_hourly_report','args':{'hour':0},
        'response':{'markdown':'**Observed** <script>untrusted()</script>','available':True,'provider_id':'private'}},
        {'name':'query_video_minute','arguments':{'minute':1,'question':'What is visible?'},'response':None},
        {'name':'missing_response','args':{}}]
    write(path,outcome)
    result=export(*publication,reviewed=True)
    question=result['rows'][1]['questions'][0]
    assert question['options']=={'A':'a','B':'b'}
    assert question['trace'][0]['input']=={'hour':0}
    assert question['trace'][0]['output']=={'markdown':'**Observed** <script>untrusted()</script>','available':True}
    assert question['trace'][1]['input']=={'minute':1,'question':'What is visible?'}
    assert question['trace'][1]['output'] is None
    assert 'output' not in question['trace'][2]


def test_generic_export_uses_frozen_duration_question_count_and_derived_paths(publication):
    result=export(*publication,reviewed=True)
    assert result['id']=='recorded-video-aaaaaaaaaaaa'
    assert result['title']=='Recorded video · three approaches'
    assert result['question_count']==1 and '10 seconds' in result['source_label']
    row=result['rows'][0]
    assert row['result_summary']=='Same 1 frozen question and 10 seconds of source content.'
    assert row['questions'][0]['trace_href']=='/benchmark/recorded-video-aaaaaaaaaaaa/q0-direct_argon.json'
    text=''.join(path.read_text() for path in publication[-1].glob('*.json'))
    assert 'jockey' not in text.lower() and '411' not in text
    assert '10 seconds of input video' in text


def test_explicit_publication_identity_does_not_change_measured_scope(publication):
    result=export(*publication,reviewed=True,study_id='surgery-01',title='Surgical pilot',public_base='/benchmark/surgery')
    assert result['id']=='surgery-01' and result['title']=='Surgical pilot'
    assert result['rows'][3]['evidence_href']=='/benchmark/surgery/provenance.json'
    assert result['rows'][3]['questions'][0]['trace_href']=='/benchmark/surgery/q0-tracer_recursive.json'
    assert result['question_count']==1 and '10 seconds' in result['source_label']


@pytest.mark.parametrize('settings',[{'study_id':'../escape'},{'public_base':'https://example.com/'},
    {'public_base':'/benchmark/../private'},{'public_base':'/benchmark/test?key=secret'},{'title':''}])
def test_invalid_publication_metadata_fails_before_output(publication,settings):
    with pytest.raises(ValueError):export(*publication,reviewed=True,**settings)
    assert not publication[-1].exists()


def test_absent_tracer_tool_calls_are_not_described_as_agentic_navigation(publication):
    path=publication[0]/'q0/tracer/outcome.json'
    value=json.loads(path.read_text());value['agent']['tool_calls']=[];value['provider']=None;write(path,value)
    result=export(*publication,reviewed=True)
    assert result['rows'][1]['questions'][0]['trace'][0]['type']=='No recorded tool calls'
