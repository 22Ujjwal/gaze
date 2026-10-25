import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { renderSources } from '../web/cases/catalog.js';
import { renderComparison, summarizeComparison } from '../web/benchmark/app.js';
import { renderInspection } from '../web/cases/app.js';
import { safeHref, previewUrl, scoreLabel } from '../web/cases/model.mjs';
import { createDocumentaryTimeline } from '../web/documentary/events.mjs';
import { renderAnalysis } from '../live/assets/state.mjs';

const require=createRequire(new URL('../live/package.json',import.meta.url));
const {JSDOM}=require('jsdom');
const page=name=>readFileSync(new URL(`../web/${name}`,import.meta.url),'utf8');
const dom=name=>new JSDOM(page(name),{url:'https://example.test/',pretendToBeVisual:true});
const rows=()=>[
  {id:'direct_argon',label:'Direct Argon',status:'completed',score:{correct:1,total:1},result_summary:'Saved synthetic answer.',usage:{answer_tokens:20,index_tokens:null,total_tokens:20},questions:[{id:'q1',question:'Synthetic color sequence?',answer:'<script>attack()</script> Blue then red.',reference:'A',correct:true,citations:[{label:'0–3 seconds',url:'https://www.youtube.com/watch?v=Uc-VmUuK-No&t=0'},{label:'Bad link',url:'javascript:attack()'}],usage:{total_tokens:20},trace:[{type:'video tool',summary:'<img src=x onerror=attack()> kept as text'}]}]},
  {id:'tracer_argon',label:'Argon + TRACER',status:'incomplete',score:{correct:1,total:1},result_summary:'Incomplete saved attempt.',usage:{answer_tokens:null,index_tokens:10,total_tokens:null}},
  {id:'paper_context',label:'Paper context',status:'completed',score:{correct:61,total:100},result_summary:'A separate dataset.',usage:{total_tokens:0}},
  {id:'tracer_recursive',label:'Argon + TRACER + recursive inspection',status:'not_run',score:null,usage:{total_tokens:null}},
];

test('source cards render real source identifiers and do not invent an unrun timeline',()=>{
  const instance=dom('index.html');const document=instance.window.document;
  renderSources(document.getElementById('source-cards'),{schema_version:1,cases:[
    {id:'a',title:'Emergency test',kind:'documentary',status:'ready',source:{youtube_id:'Uc-VmUuK-No',url:'https://www.youtube.com/watch?v=Uc-VmUuK-No',duration_seconds:7565.761},summary:'Saved events.',timeline_href:'/cases/?case=a'},
    {id:'b',title:'Surgery <img src=x onerror=attack()>',kind:'operation',status:'source_only',source:{url:'https://jomi.com/article/336/example'},summary:'No analysis yet.'},
  ]});
  const cards=document.querySelectorAll('.source-card');assert.equal(cards.length,2);
  assert.equal(cards[0].querySelector('iframe'),null);
  const play=cards[0].querySelector('button.play-facade');
  assert.equal(play.dataset.src,'https://www.youtube-nocookie.com/embed/Uc-VmUuK-No');
  assert.equal(play.querySelector('img').src,'https://i.ytimg.com/vi/Uc-VmUuK-No/hqdefault.jpg');
  play.click();
  assert.equal(cards[0].querySelector('iframe').src,'https://www.youtube-nocookie.com/embed/Uc-VmUuK-No?autoplay=1');
  assert.match(cards[0].textContent,/2 h 6 min/);
  assert.equal(cards[1].querySelectorAll('iframe,img,.primary-action').length,0);
  assert.match(cards[1].textContent,/analysis not run/);
  assert.match(cards[1].textContent,/<img/);instance.window.close();
});

test('links reject active protocols, credential URLs and unapproved embed hosts',()=>{
  for(const href of ['javascript:alert(1)','data:text/html,bad','//evil.test/a','https://user:password@example.test/','/\\evil.test/a','https://example.test/a\n'])assert.equal(safeHref(href),null);
  assert.equal(safeHref('/cases/?case=a#inspection'),'/cases/?case=a#inspection');
  assert.equal(safeHref('#answers-direct_argon'),'#answers-direct_argon');
  assert.equal(previewUrl({embed_url:'https://evil.test/embed'}),null);
  assert.equal(previewUrl({youtube_id:'bad'}),null);
  assert.equal(previewUrl({embed_url:'https://jomi.com/embed/336'}),'https://jomi.com/embed/336');
  assert.equal(previewUrl({embed_url:'https://fast.wistia.net/embed/iframe/rzx9sgyctn'}),'https://fast.wistia.net/embed/iframe/rzx9sgyctn');
  for (const url of ['https://fast.wistia.net.evil.test/embed/iframe/rzx9sgyctn','https://fast.wistia.net/other/path','https://user@fast.wistia.net/embed/iframe/rzx9sgyctn']) assert.equal(previewUrl({embed_url:url}),null);
});

test('four result rows distinguish paper context, unknown usage and incomplete scoring',()=>{
  const instance=dom('benchmark/index.html');const document=instance.window.document;
  renderComparison(document,{title:'Fixture',paired:true,question_count:1,reference_status:'Frozen synthetic reference',rows:rows()});
  assert.equal(document.querySelectorAll('#comparison-rows tr').length,4);
  const paper=document.querySelector('[data-arm=paper_context]');
  assert.match(paper.textContent,/Different dataset/);assert.doesNotMatch(paper.textContent,/61 \/ 100 correct/);
  const incomplete=document.querySelector('[data-arm=tracer_argon]');assert.match(incomplete.textContent,/Incomplete/);assert.match(incomplete.textContent,/Not reported/);assert.doesNotMatch(incomplete.textContent,/1 \/ 1 correct/);
  const unrun=document.querySelector('[data-arm=tracer_recursive]');assert.match(unrun.textContent,/Not run/);assert.match(unrun.textContent,/No run/);
  assert.equal(document.querySelectorAll('#question-results script,#question-results img').length,0);
  assert.equal(document.querySelectorAll('a[href^="javascript:"]').length,0);
  assert.match(document.getElementById('question-results').textContent,/<script>attack/);
  assert.match(document.getElementById('question-results').textContent,/Reference: A/);
  assert.equal(document.querySelector('.evidence-links a[href^="#"]').getAttribute('href'),'#answers-direct_argon');
  instance.window.close();
});

test('missing comparison rows and invalid denominators are not silently filled',()=>{
  const instance=dom('benchmark/index.html');
  assert.throws(()=>renderComparison(instance.window.document,{rows:rows().slice(0,3)}),/four/);
  assert.throws(()=>renderComparison(instance.window.document,{rows:[...rows(),rows()[0]]}),/four/);
  assert.equal(scoreLabel({id:'direct_argon',status:'completed',score:{correct:1,total:0}}),'Not scored');
  assert.equal(scoreLabel({id:'direct_argon',status:'not_run',score:{correct:1,total:1}}),'Not run');
  instance.window.close();
});

test('recursive usage exposes preparation and selection costs independently of the index',()=>{
  const instance=dom('benchmark/index.html');const data=rows();
  data[3]={...data[3],status:'completed',usage:{answer_tokens:10,index_tokens:20,recursive_preparation_tokens:30,first_pass_selection_tokens:40,total_tokens:null,accounting_complete:false,prior_attempt_tokens:null,prior_attempt_unknown_count:1,historical_attempts_complete:false,reported_component_tokens:107,elapsed_seconds:4.25}};
  renderComparison(instance.window.document,{rows:data});
  const cell=instance.window.document.querySelector('[data-arm=tracer_recursive] .usage-cell');
  const text=cell.textContent;
  assert.equal(cell.querySelector('.method-usage').textContent,'Answering + method preparation60 tokens');
  const accounting=cell.querySelector('.usage-details');
  assert.equal(accounting.open,false);
  assert.equal(accounting.querySelector('summary').textContent,'Full accounting');
  assert.match(accounting.textContent,/First-pass selection context40/);
  assert.match(text,/TRACER index20/);assert.match(text,/Clip \/ frame \/ crop preparation30/);
  assert.match(text,/First-pass selection context40/);assert.match(text,/TotalNot reported/);
  assert.match(text,/Prior discovery attemptsNot reported/);assert.match(text,/Reported subtotal107/);assert.match(text,/1 prior discovery attempt\(s\) have unknown usage/);
  assert.match(text,/Accounting incomplete/);assert.match(text,/4.25 s · answering wall time/);assert.doesNotMatch(text,/reported wall time/);instance.window.close();
});

test('primary method usage stays unknown if any required component is missing or invalid',()=>{
  const instance=dom('benchmark/index.html');const document=instance.window.document;
  const complete={answer_tokens:10,index_tokens:0,recursive_preparation_tokens:0,first_pass_selection_tokens:900,total_tokens:910};
  for(const key of ['answer_tokens','index_tokens','recursive_preparation_tokens']) {
    for(const missing of [undefined,null,NaN,-1,'10',true]) {
      const data=rows();data[0].usage={...complete,[key]:missing};
      renderComparison(document,{rows:data});
      assert.equal(document.querySelector('[data-arm=direct_argon] .method-usage strong').textContent,'Not reported');
    }
  }
  const data=rows();data[0].usage=complete;renderComparison(document,{rows:data});
  const cell=document.querySelector('[data-arm=direct_argon] .usage-cell');
  assert.equal(cell.querySelector('.method-usage strong').textContent,'10 tokens');
  assert.equal(cell.querySelector('.usage-details').open,false);
  assert.match(cell.querySelector('.usage-details').textContent,/First-pass selection context900/);
  assert.match(cell.querySelector('.usage-details').textContent,/Total910/);
  instance.window.close();
});

test('frozen options and collapsed actual tool I/O remain safe and preserve values',()=>{
  const instance=dom('benchmark/index.html');const document=instance.window.document;const data=rows();
  data[0].questions[0].options={B:'<img src=x onerror=attack()>',A:'The second displayed option'};
  data[0].questions[0].trace=[
    {type:'get_case_inspection',input:{clip_index:0,question:'<script>attack()</script>'},output:{observations:['Visible movement'],available:false,count:0,missing:null}},
    {type:'text_output',input:null,output:'## Visible evidence\n\n**Reported** <img src=x onerror=attack()> [unsafe](javascript:attack())'},
    {type:'missing_output',input:{}},
  ];
  renderComparison(document,{rows:data},renderAnalysis);
  const options=[...document.querySelectorAll('.question-options li')];
  assert.equal(options[0].textContent,'B. <img src=x onerror=attack()>');
  assert.equal(options[1].textContent,'A. The second displayed option');
  const steps=document.querySelectorAll('.tool-step');assert.equal(steps.length,3);
  assert.equal(steps[0].open,false);assert.equal(steps[1].open,false);
  assert.deepEqual(JSON.parse(steps[0].querySelector('.tool-input').textContent),{clip_index:0,question:'<script>attack()</script>'});
  assert.deepEqual(JSON.parse(steps[0].querySelector('.tool-output').textContent),{observations:['Visible movement'],available:false,count:0,missing:null});
  assert.equal(steps[1].querySelector('.tool-input').textContent,'null');
  assert.equal(steps[1].querySelector('.tool-output h2').textContent,'Visible evidence');
  assert.equal(steps[1].querySelector('.tool-output strong').textContent,'Reported');
  assert.match(steps[2].textContent,/No output was recorded/);
  assert.equal(document.querySelectorAll('#question-results script,#question-results img,#question-results a[href^="javascript:"]').length,0);
  instance.window.close();
});

test('inspection uses original decoded time, preserves no-crop outcome and does not fabricate pixels',()=>{
  const instance=dom('cases/index.html');const document=instance.window.document;const seeks=[];
  const fixture={schema_version:1,kind:'case_video_inspection',status:'completed',source:{url:'https://example.test/source',case_id:'case-a'},run:{generation_slots_started:2,reported_tokens:500,usage_complete:false,scored:false},clips:[{
    id:'clip-1',status:'completed',source_interval:{start_seconds:1000,end_seconds:1010},observations:[{source_start_seconds:1001,source_end_seconds:1002,view:'<img src=x onerror=attack()>',visible_actions:['Synthetic hand action'],audible_or_narrated:[],on_screen_text:[],uncertainty:'Ambiguous.'}],
    frame_checks:[{frame_index:0,video_proposal:{clip_seconds:1.05,visible_reason:'Inspect the hand.'},requested_source_seconds:1001.05,decoded_source_seconds:1001.08,decoded_clip_seconds:1.08,sha256:'abc',width:100,height:100,image_observation:{visible_description:'An interview cutaway.',manual_action_visible:false,region:null,uncertainty:'No manual action.'},verification_status:'frame_model_reports_no_manual_action'}],crop_status:'no_region_proposed',crop_analysis:null,stages:[{role:'frames',status:'completed',reported_tokens:500}],
  }]};
  renderInspection(document.getElementById('inspection-output'),fixture,{onSeek:value=>seeks.push(value)});
  assert.equal(document.querySelector('.inspection-clip').tagName,'DETAILS');
  assert.equal(document.querySelector('.inspection-clip').open,true);
  assert.equal(document.querySelector('.observation-details').open,false);
  assert.ok(document.querySelector('.inspection-frames').compareDocumentPosition(document.querySelector('.observation-details')) & instance.window.Node.DOCUMENT_POSITION_FOLLOWING);
  assert.match(document.getElementById('inspection-output').textContent,/Accounting incomplete/);
  assert.match(document.getElementById('inspection-output').textContent,/no region proposed/);
  assert.equal(document.querySelectorAll('#inspection-output img').length,0);
  assert.match(document.getElementById('inspection-output').textContent,/Image is not published here/);
  document.querySelector('.frame-check .timestamp').click();assert.equal(seeks.at(-1),1001.08);
  document.querySelector('.inspection-observation .timestamp').click();assert.equal(seeks.at(-1),1001);
  assert.equal(document.querySelectorAll('#inspection-output script').length,0);
  instance.window.close();
});

test('only the first inspection interval is expanded and every interval exposes its status',()=>{
  const instance=dom('cases/index.html');const document=instance.window.document;
  const clip=id=>({id,status:'completed',source_interval:{start_seconds:10,end_seconds:20},observations:[],frame_checks:[],crop_analysis:null,crop_status:'no_keyframe_proposed',stages:[]});
  renderInspection(document.getElementById('inspection-output'),{schema_version:1,kind:'case_video_inspection',status:'completed',run:{scored:false},clips:[clip('clip-001'),clip('clip-002')]});
  const sections=document.querySelectorAll('.inspection-clip');assert.equal(sections[0].open,true);assert.equal(sections[1].open,false);
  for(const section of sections){assert.match(section.querySelector('summary').textContent,/00:00:10–00:00:20/);assert.match(section.querySelector('summary').textContent,/Completed/);}
  instance.window.close();
});

test('new case page runs the unchanged upstream-derived timeline and seeks final source interval',()=>{
  const instance=dom('cases/index.html');const document=instance.window.document;const seeks=[];
  const data={source:{duration_seconds:100},analysis:{patient_threads:[{id:'one',label:'Synthetic case'}],events:[{id:'final',thread_id:'one',start_seconds:99,end_seconds:100,category:'transition',summary:'Final synthetic interval.',uncertainty:''}]}};
  const timeline=createDocumentaryTimeline({data,document,onSeek:seconds=>seeks.push(seconds),onSelect:()=>{}});
  const row=document.querySelector('#manualEventsTableBody tr');row.dispatchEvent(new instance.window.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  assert.equal(seeks.at(-1),99);assert.equal(document.getElementById('viewEnd').textContent,'00:01:40');
  timeline.applyFilters({search:'no such observation'});assert.equal(document.getElementById('noMatches').hidden,false);
  instance.window.close();
});

test('verdict states shared scores and token ratio only for completed scored arms',()=>{
  const arm=(id,label,answer,index,prep)=>({id,label,status:'completed',score:{correct:3,total:3},usage:{answer_tokens:answer,index_tokens:index,recursive_preparation_tokens:prep}});
  const paper={id:'paper_context',label:'Paper',status:'paper_context',score:null,usage:{}};
  const base=[arm('direct_argon','Direct Argon',100,0,0),arm('tracer_argon','Argon + TRACER',1400,100,0),arm('tracer_recursive','Recursive',500,100,100),paper];
  assert.equal(summarizeComparison({rows:base}),'All three approaches scored 3/3. Direct Argon used 15× fewer tokens than Argon + TRACER.');
  const unknown=structuredClone(base);unknown[1].usage.answer_tokens=null;
  assert.equal(summarizeComparison({rows:unknown}),'All three approaches scored 3/3. Direct Argon used 7× fewer tokens than Recursive.');
  const incomplete=structuredClone(base);incomplete[2].status='incomplete';
  assert.equal(summarizeComparison({rows:incomplete}),null);
  const instance=dom('benchmark/index.html');const document=instance.window.document;
  renderComparison(document,{rows:base.map(row=>({...row,result_summary:'Same questions.',caveat:'Fixed order.'}))});
  assert.equal(document.querySelector('[data-arm=direct_argon]').textContent.includes('Fixed order.'),false);
  assert.match(document.getElementById('comparison-reference').textContent,/Fixed order\./);
  assert.match(document.querySelector('[data-arm=paper_context]').textContent,/Fixed order\./);
  assert.equal(document.querySelector('#comparison-rows tr:last-child').dataset.arm,'paper_context');
  instance.window.close();
});
