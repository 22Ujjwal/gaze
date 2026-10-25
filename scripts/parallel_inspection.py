#!/usr/bin/env python3
"""Bounded parallel source-video inspection. No scoring, downloads or publication.

Each independent clip follows video -> actual frames -> independent crops.
Provider calls share a semaphore; separate artifact directories preserve every
request and failure. Existing version-one inspection and recovery are unchanged.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import threading
import time
from typing import Annotated

from imageio_ffmpeg import get_ffmpeg_exe
from pydantic import Field

try:
    from . import case_inspection as case
    from .video_evidence import extract_evidence, _source_media, _run, _decoded_frames
    from .prepare_video import sha256_file
except ImportError:
    import case_inspection as case
    from video_evidence import extract_evidence, _source_media, _run, _decoded_frames
    from prepare_video import sha256_file

MAX_FRAMES = 4
MAX_WORKERS = 4
VIDEO_OUTPUT_TOKENS = 32768
IMAGE_OUTPUT_TOKENS = 8192
THINKING = 'high'


class ClipAnalysis(case.ClipAnalysis):
    keyframes: Annotated[list[case.Keyframe], Field(max_length=MAX_FRAMES)]


class FrameObservation(case.FrameObservation):
    frame_index: Annotated[int, Field(ge=0, le=MAX_FRAMES-1)]


class FrameAnalysis(case.Record):
    frames: Annotated[list[FrameObservation], Field(min_length=1, max_length=MAX_FRAMES)]


def clip_prompt(duration, max_frames=4):
    return case._schema_prompt(f"""Inspect the entire supplied {duration:g}-second clip. Produce a dense chronological
record of distinct visible action changes, separating visible evidence, narration,
screen text and uncertainty. Use narrow clip-relative intervals, not wall-clock
or clinical time. Do not pad a quota. Propose up to {max_frames} distinct chronological
keyframes at different visible manual interactions worth inspecting in actual
pixels. Prefer useful different views/actions; return fewer or none when evidence
does not support them. These are unverified proposals. All times must be inside
this clip. No earlier summary, expected procedure, question or answer is supplied.""", ClipAnalysis)


def frame_prompt(count):
    return case._schema_prompt(f"""Inspect these {count} actual decoded video frames independently. Images are ordered
by frame_index 0 through {count-1}. Describe only each image itself; no video
summary or expected label is provided. A single frame cannot establish temporal
sequence. Set manual_action_visible false when none is visible, and null if
unclear. Propose at most one useful region per frame only when a manual action
is actually visible; otherwise region must be null. box_2d is
[ymin,xmin,ymax,xmax], normalized 0–1000 on the entire displayed image, with
positive area and no out-of-bounds extrapolation. These are decoded source pixels
from the supplied recording, which may be a disclosed video derivative; they are
not generated or enhanced images.""", FrameAnalysis)


def validate_clip(raw, duration, max_frames=4):
    parsed = ClipAnalysis.model_validate_json(raw).model_dump(mode='json')
    previous = -1
    for row in parsed['observations']:
        if not 0 <= row['start_seconds'] < row['end_seconds'] <= duration or row['start_seconds'] < previous:
            raise ValueError('Observation times are outside the clip or unordered.')
        previous = row['start_seconds']
    times = [row['clip_seconds'] for row in parsed['keyframes']]
    if len(times) > max_frames or times != sorted(set(times)) or any(not 0 <= t < duration for t in times):
        raise ValueError('Frame proposals exceed bounds, configured count or chronological order.')
    return parsed


def validate_frames(raw, count):
    value, _ = case.normalize_frame_coordinates(raw)
    parsed = FrameAnalysis.model_validate_json(json.dumps(value)).model_dump(mode='json')
    if [row['frame_index'] for row in parsed['frames']] != list(range(count)):
        raise ValueError('Every supplied frame needs exactly one ordered output.')
    for row in parsed['frames']:
        if row['region'] is not None:
            y1, x1, y2, x2 = row['region']['box_2d']
            if y1 >= y2 or x1 >= x2 or row['manual_action_visible'] is not True:
                raise ValueError('Region requires visible manual action and positive in-bounds area.')
    return parsed


def build_parallel_plan(index_path, case_id, *, event_ids, max_frames=4, max_crops=4, workers=2):
    if (type(max_frames) is not int or not 1 <= max_frames <= MAX_FRAMES
            or type(max_crops) is not int or not 0 <= max_crops <= max_frames
            or type(workers) is not int or not 1 <= workers <= MAX_WORKERS):
        raise ValueError('Use 1–4 frames, 0–frame-count crops and 1–4 workers.')
    plan = case.build_case_plan(index_path, case_id, selected_event_ids=event_ids)
    intervals = plan['source_intervals']
    plan.update(protocol='parallel_case_inspection_v2', module_sha256=sha256_file(Path(__file__)),
                dependency_sha256={'case_inspection.py': sha256_file(Path(case.__file__)),
                                   'video_evidence.py': sha256_file(Path(extract_evidence.__code__.co_filename))})
    plan['configuration'] = {'max_frames_per_clip': max_frames, 'max_crops_per_clip': max_crops,
                             'clip_workers': workers, 'max_concurrent_provider_calls': workers,
                             'video_thinking':THINKING,'image_thinking':THINKING,'image_media_resolution':'high',
                             'crop_selection': 'Earliest valid visible-manual-action regions, at most configured count.'}
    plan['budget'].update(video_calls=len(intervals), max_frame_calls=len(intervals),
                          max_crop_calls=len(intervals)*max_crops, max_generation_requests=len(intervals)*(2+max_crops),
                          video_output_tokens=VIDEO_OUTPUT_TOKENS,image_output_tokens=IMAGE_OUTPUT_TOKENS)
    digest = lambda text: hashlib.sha256(text.encode()).hexdigest()
    plan['prompt_sha256'] = {'video': [digest(clip_prompt(i['end_seconds']-i['start_seconds'],max_frames)) for i in intervals],
                            'frames': {str(n): digest(frame_prompt(n)) for n in range(1,max_frames+1)},
                            'crop': digest(case.crop_prompt())}
    return plan


def select_timeline_phases(index_path, case_id, count=4):
    """Question-blind policy: longest eligible phase in each chronological bin."""
    if type(count) is not int or not 1 <= count <= 4:
        raise ValueError('Select 1–4 phases.')
    payload = json.loads(Path(index_path).read_text())
    excluded = r'animation|animated|diagram|illustration|introduction|introductory|preoperative explanation'
    events = sorted([e for e in payload['analysis']['events'] if e['thread_id']==case_id
        and e['category']=='procedure' and e['evidence_type'] in {'visible','mixed'}
        and 0 < e['end_seconds']-e['start_seconds'] <= 300
        and not re.search(excluded,e['summary'],re.I)],key=lambda e:(e['start_seconds'],e['id']))
    if len(events) < count:
        raise ValueError('Not enough eligible indexed procedure phases; no substitution.')
    bins = [events[i*len(events)//count:(i+1)*len(events)//count] for i in range(count)]
    selected = [min(rows,key=lambda e:(-(e['end_seconds']-e['start_seconds']),e['start_seconds'],e['id'])) for rows in bins]
    if any(a['end_seconds'] >= b['start_seconds'] for a,b in zip(selected,selected[1:])):
        raise ValueError('Selected phases overlap or touch; no answer-guided replacement.')
    return {'protocol':'chronological_bins_longest_v1','count':count,'index_sha256':sha256_file(Path(index_path)),
            'selection':'Sort eligible procedure events chronologically; divide into equal-count contiguous bins; select longest in each bin, ties earliest then ID. Require disjoint, nonadjacent phases.',
            'eligibility':{'category':'procedure','evidence_types':['visible','mixed'],'duration_max_seconds':300,'excluded_summary_regex':excluded},
            'bins':[[e['id'] for e in rows] for rows in bins], 'event_ids':[e['id'] for e in selected],
            'intervals':[{'start_seconds':e['start_seconds'],'end_seconds':e['end_seconds']} for e in selected],
            'no_questions_or_reference_answers':True,'expected_procedure_in_model_prompt':False}


def prepare_acquisitions(video, index_path, case_id, event_ids, out, *, workers=2):
    """Extract actual full-resolution audiovisual clips; no model calls."""
    video, index_path, out = Path(video).resolve(), Path(index_path).resolve(), Path(out).resolve()
    if out.exists():
        raise ValueError('Acquisition output already exists.')
    plan = build_parallel_plan(index_path,case_id,event_ids=event_ids,workers=workers)
    payload = json.loads(index_path.read_text())
    source_hash = sha256_file(video)
    if payload['source'].get('sha256') != source_hash:
        raise ValueError('Local full source differs from the frozen first-pass source hash.')
    out.mkdir(parents=True,exist_ok=False)
    case._save(out/'plan.json',plan)
    ffmpeg = get_ffmpeg_exe()
    def extract(interval):
        folder = out/interval['id']
        evidence = extract_evidence(video,folder,interval['start_seconds'],interval['end_seconds'])
        excerpt = folder/evidence['clip']['path']
        media,inputs = _source_media(ffmpeg,excerpt)
        encoded = _decoded_frames(_run(ffmpeg,[*inputs,'-map','0:v:0','-vf','showinfo','-frames:v','1','-an','-f','null','-']))[0]
        first = evidence['clip']['first_source_frame']
        value = {'status':'completed','source_url':plan['source_url'],'first_pass_sha256':plan['index_sha256'],
            'requested_source_interval':{**interval,'end_exclusive':True},
            'source_seconds_equals_excerpt_seconds_plus':first['decoded_source_seconds']-encoded['decoded_source_seconds'],
            'first_source_frame':first,'first_encoded_frame':encoded,'last_source_frame':evidence['clip']['last_source_frame'],
            'excerpt':{'path':excerpt.name,'sha256':sha256_file(excerpt),'duration_seconds':media['duration_seconds'],'has_audio':media['has_audio']},
            'full_source_sha256':source_hash,'extractor_manifest_sha256':sha256_file(folder/'manifest.json'),
            'derivative':'Full decoded resolution source excerpt, re-encoded H.264 CRF18 and trimmed/re-encoded AAC audio. Actual source pixels, not generated imagery. Local file clock, not independently aligned publisher-browser time.'}
        path = folder/'source-acquisition.json'
        case._save(path,value)
        case._acquisition(path,interval,plan)
        return path
    with ThreadPoolExecutor(max_workers=workers) as pool:
        paths = list(pool.map(extract,plan['source_intervals']))
    if sha256_file(video) != source_hash:
        raise ValueError('Full source changed during acquisition.')
    return paths


def create_preview(video, target, center_seconds, duration_seconds):
    """Short muted 4fps/320px GIF; actual source pixels with declared resampling."""
    target = Path(target)
    if target.exists():
        raise ValueError('Preview already exists.')
    start = max(0,center_seconds-3)
    end = min(duration_seconds,start+6)
    ffmpeg = get_ffmpeg_exe()
    source_hash = sha256_file(video)
    _,inputs = _source_media(ffmpeg,video)
    filters = f"trim=start={start}:end={end},showinfo,setpts=PTS-STARTPTS,fps=4,scale='min(320,iw)':-2:flags=lanczos"
    decoded = _decoded_frames(_run(ffmpeg,[*inputs,'-map','0:v:0','-vf',filters,'-an','-loop','0',str(target)]))
    if any(not start <= row['decoded_source_seconds'] < end for row in decoded) or sha256_file(video) != source_hash:
        raise ValueError('Preview source or decoded bounds changed.')
    content = target.read_bytes()
    if content[:6] not in {b'GIF87a',b'GIF89a'}:
        raise ValueError('Expected encoded GIF preview.')
    width,height = struct.unpack('<HH',content[6:10])
    return {'path':target.name,'sha256':sha256_file(target),'source_sha256':source_hash,'size_bytes':target.stat().st_size,
            'start_seconds':start,'end_seconds':end,'decoded_first_seconds':decoded[0]['decoded_source_seconds'],
            'decoded_last_seconds':decoded[-1]['decoded_source_seconds'],'fps':4,'muted':True,'width':width,'height':height,
            'derivative':'Muted GIF, resampled to 4fps and at most320px width; palette quantization, no generated frames or enhancement.'}


def inspect_parallel(index_path, case_id, acquisitions, out, *, event_ids, max_frames=4, max_crops=4,
                     workers=2, on_progress=None, video_runner=case.agentic_video.analyze_agentic_video,
                     image_client_factory=case.create_client):
    """Run independent clips concurrently, globally bounding all provider calls.

    on_progress receives {clip_id,stage_id,status,generation_slots_started,...}.
    Callback failures are recorded but cannot cancel calls or their cleanup.
    A failed clip preserves its result while independent clips finish normally.
    """
    out,index_path = Path(out).resolve(),Path(index_path).resolve()
    if out.exists():
        raise ValueError('Output exists; choose a new run directory.')
    plan = build_parallel_plan(index_path,case_id,event_ids=event_ids,max_frames=max_frames,max_crops=max_crops,workers=workers)
    if len(acquisitions) != len(plan['source_intervals']):
        raise ValueError('Supply one acquisition per frozen interval.')
    sources = [case._acquisition(p,i,plan) for p,i in zip(acquisitions,plan['source_intervals'])]
    out.mkdir(parents=True,exist_ok=False);out.chmod(0o700)
    shutil.copyfile(index_path,out/'first-pass-index.json')
    if sha256_file(out/'first-pass-index.json') != plan['index_sha256']:
        raise ValueError('Index changed before inference.')
    case._save(out/'plan.json',plan)
    lock,provider = threading.Lock(),threading.BoundedSemaphore(workers)
    accounting = {'generation_slots_started':0,'provider_calls_in_flight':0,'peak_provider_calls_in_flight':0,'callback_errors':[]}
    started,clock = dt.datetime.now(dt.timezone.utc).isoformat(),time.monotonic()
    def progress(clip_id,stage_id,status):
        with lock:
            event = {'clip_id':clip_id,'stage_id':stage_id,'status':status,
                     'generation_slots_started':accounting['generation_slots_started'],
                     'max_generation_requests':plan['budget']['max_generation_requests'],
                     'elapsed_seconds':time.monotonic()-clock}
            with (out/'progress.jsonl').open('a') as stream:
                stream.write(json.dumps(event)+'\n')
            case._save(out/'progress.json',event)
        if on_progress:
            try:on_progress(event)
            except Exception as exc:
                with lock:accounting['callback_errors'].append(type(exc).__name__)
    def paid(clip_id,stage_id,operation):
        with provider:
            with lock:
                if accounting['generation_slots_started'] >= plan['budget']['max_generation_requests']:
                    raise ValueError('Frozen request budget exhausted.')
                accounting['generation_slots_started'] += 1
                accounting['provider_calls_in_flight'] += 1
                accounting['peak_provider_calls_in_flight'] = max(accounting['peak_provider_calls_in_flight'],accounting['provider_calls_in_flight'])
            try:
                progress(clip_id,stage_id,'running')
                value = operation()
                progress(clip_id,stage_id,'completed')
                return value
            except Exception:
                progress(clip_id,stage_id,'failed')
                raise
            finally:
                with lock:accounting['provider_calls_in_flight'] -= 1
    def one_clip(interval,source,crop_pool):
        folder = out/interval['id'];folder.mkdir()
        source_video = source['video']
        clip = {'id':interval['id'],'status':'running','source_interval':interval,
            'source_excerpt':{k:source[k] for k in ['sha256','manifest_sha256','duration_seconds','source_offset_seconds','has_audio','derivative']},
            'observations':[],'continuity_limits':[],'frame_checks':[],'crops':[],
            'media':{'clip':None,'previews':[]},'stages':[]}
        case._save(folder/'source.json',{**source,'video':str(source_video),'manifest':str(source['manifest'])})
        stage_paths = [('video','video','video',None),('frames','frames','frames',None)]
        def save():case._save(folder/'clip-analysis.json',clip)
        save()
        try:
            if sha256_file(source_video) != source['sha256']:
                raise ValueError('Source changed after preflight.')
            media_dir=folder/'media';media_dir.mkdir()
            shutil.copyfile(source_video,media_dir/'source-clip.mp4')
            if sha256_file(media_dir/'source-clip.mp4') != source['sha256']:
                raise ValueError('Playable source copy changed.')
            clip['media']['clip']={'path':'media/source-clip.mp4','sha256':source['sha256'],
                'size_bytes':source_video.stat().st_size,'duration_seconds':source['duration_seconds'],
                'has_audio':source['has_audio'],'derivative':source['derivative']}
            video = paid(clip['id'],'video',lambda:video_runner(source_video,folder/'video',media_kind='general',
                prompt_override=clip_prompt(source['duration_seconds'],max_frames),max_output_tokens=VIDEO_OUTPUT_TOKENS,
                thinking=THINKING,poll_seconds=3,timeout_seconds=1200))
            if (video['status']!='completed' or video.get('recording_errors') or video.get('interaction_recording_errors')
                    or video.get('source',{}).get('sha256')!=source['sha256']):
                raise ValueError('Video result incomplete or source/trace mismatch.')
            parsed=validate_clip((folder/'video/analysis.md').read_text(),source['duration_seconds'],max_frames)
            case._save(folder/'video/parsed.json',parsed)
            offset=source['source_offset_seconds']
            clip['observations']=[{**row,'source_start_seconds':offset+row['start_seconds'],
                'source_end_seconds':offset+row['end_seconds'],'time_basis':'source video playback, not clinical duration'} for row in parsed['observations']]
            clip['continuity_limits']=parsed['continuity_limits']
            paths=[]
            for index,proposal in enumerate(parsed['keyframes']):
                t=proposal['clip_seconds']
                evidence=extract_evidence(source_video,folder/f'frame-{index:02d}',t,min(t+1,source['duration_seconds']),include_clip=False)
                frame=evidence['frames'][0]
                if evidence['source']['sha256']!=source['sha256']:
                    raise ValueError('Frame source changed.')
                path=folder/f'frame-{index:02d}'/frame['path'];paths.append(path)
                clip['frame_checks'].append({'frame_index':index,'video_proposal':proposal,
                    'requested_source_seconds':offset+t,'decoded_clip_seconds':frame['decoded_source_seconds'],
                    'decoded_source_seconds':offset+frame['decoded_source_seconds'],'sha256':frame['sha256'],
                    'width':frame['width'],'height':frame['height'],'path':str(path.relative_to(folder)),
                    'image_observation':None,'verification_status':'not_started'})
                preview=create_preview(source_video,media_dir/f'frame-{index:02d}.gif',t,source['duration_seconds'])
                clip['media']['previews'].append({**preview,'path':f"media/{preview['path']}",'frame_index':index,
                    'source_start_seconds':offset+preview['start_seconds'],'source_end_seconds':offset+preview['end_seconds']})
            save()
            if paths:
                observations=paid(clip['id'],'frames',lambda:case._image_call(folder/'frames','frames',frame_prompt(len(paths)),paths,
                    {'source_excerpt_sha256':source['sha256'],'frame_sha256':[f['sha256'] for f in clip['frame_checks']]},
                    lambda raw:validate_frames(raw,len(paths)),image_client_factory,thinking=THINKING,max_output_tokens=IMAGE_OUTPUT_TOKENS))
                for frame,observation in zip(clip['frame_checks'],observations['frames']):
                    frame['image_observation']=observation
                    frame['verification_status']=('frame_model_reports_manual_action' if observation['manual_action_visible'] is True
                        else 'frame_model_reports_no_manual_action' if observation['manual_action_visible'] is False else 'frame_model_uncertain')
                candidates=[f for f in clip['frame_checks'] if f['image_observation']['region'] is not None][:max_crops]
                def inspect_crop(frame):
                    index,t=frame['frame_index'],frame['video_proposal']['clip_seconds']
                    subdir=f'crop-{index:02d}'
                    (folder/subdir).mkdir()
                    crop={'frame_index':index,'status':'running'}
                    try:
                        evidence=extract_evidence(source_video,folder/subdir/'evidence',t,min(t+1,source['duration_seconds']),
                            boxes=[{'frame_index':0,'box_2d':frame['image_observation']['region']['box_2d']}],include_clip=False)
                        item=evidence['crops'][0]
                        if evidence['source']['sha256']!=source['sha256'] or evidence['frames'][0]['sha256']!=frame['sha256']:
                            raise ValueError('Crop parent/source changed.')
                        image=folder/subdir/'evidence'/item['path']
                        crop.update(source_seconds=frame['decoded_source_seconds'],box_2d=item['box_2d'],
                            pixel_xyxy=item['pixel_xyxy'],sha256=item['sha256'],parent_frame_sha256=frame['sha256'],
                            width=item['width'],height=item['height'],path=str(image.relative_to(folder)))
                        crop['observation']=paid(clip['id'],subdir,lambda:case._image_call(folder/subdir/'model','crop',case.crop_prompt(),
                            [paths[index],image],{'source_excerpt_sha256':source['sha256'],'frame_sha256':frame['sha256'],'crop_sha256':item['sha256']},
                            lambda raw:case.CropAnalysis.model_validate_json(raw).model_dump(mode='json'),image_client_factory,
                            thinking=THINKING,max_output_tokens=IMAGE_OUTPUT_TOKENS))
                        crop['status']='completed'
                    except Exception as exc:
                        crop.update(status='failed',error={'class':type(exc).__name__})
                        case._save(folder/subdir/'failure.json',case._error(exc))
                    return crop
                stage_paths.extend((f'crop-{f["frame_index"]:02d}',f'crop-{f["frame_index"]:02d}/model','crop',f['frame_index']) for f in candidates)
                futures={crop_pool.submit(inspect_crop,f):f['frame_index'] for f in candidates}
                for future in as_completed(futures):
                    row=future.result();clip['crops'].append(row)
                    clip['crops'].sort(key=lambda c:c['frame_index'])
                    save()
                clip['crop_status']='completed' if candidates and all(c['status']=='completed' for c in clip['crops']) else 'incomplete' if candidates else 'no_region_proposed'
            else:clip['crop_status']='no_keyframe_proposed'
            if sha256_file(source_video)!=source['sha256']:
                raise ValueError('Source changed during inspection.')
            clip['status']='completed' if all(c['status']=='completed' for c in clip['crops']) else 'incomplete'
        except Exception as exc:
            clip.update(status='incomplete',error={'class':type(exc).__name__})
            case._save(folder/'failure.json',case._error(exc))
        finally:
            clip['stages']=[{**case._stage_summary(folder/path,role),'stage_id':stage_id,**({'frame_index':index} if index is not None else {})}
                            for stage_id,path,role,index in stage_paths]
            for stage in clip['stages']:
                stage['settings']={'thinking':THINKING,'max_output_tokens':VIDEO_OUTPUT_TOKENS if stage['role']=='video' else IMAGE_OUTPUT_TOKENS,
                    **({'media_resolution':'high','automatic_continuation':False} if stage['role']!='video' else {})}
            save();progress(clip['id'],'clip',clip['status'])
        return clip
    result={'schema_version':2,'kind':'parallel_case_inspection','status':'running','publication_reviewed':False,
        'source':{'url':plan['source_url'],'case_id':case_id,'index_sha256':plan['index_sha256']},'plan':plan,'clips':[],
        'run':{'scored':False,'model_requested':case.MODEL,'started_at_utc':started},
        'limitations':['Model observations and independent image descriptions are not clinical ground truth or human verification.',
            'Edited, accelerated or occluded footage does not establish clinical elapsed time, actual work time or total staffing.',
            'No questions, answers, diagnoses or scoring feedback select or guide inspection. No generated anatomy or 3D reconstruction.',
            'Source media, GIF previews and provider traces require separate review before publication.']}
    case._save(out/'result.json',result)
    with ThreadPoolExecutor(max_workers=workers) as crop_pool, ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(one_clip,i,s,crop_pool):i['id'] for i,s in zip(plan['source_intervals'],sources)}
        for future in as_completed(futures):
            result['clips'].append(future.result());result['clips'].sort(key=lambda c:c['source_interval']['start_seconds'])
            case._save(out/'result.json',result)
    stages=[s for c in result['clips'] for s in c['stages']]
    known=[s['reported_tokens'] for s in stages if type(s['reported_tokens']) is int]
    result['status']='completed' if all(c['status']=='completed' for c in result['clips']) else 'incomplete'
    result['run'].update(**accounting,reported_tokens=sum(known),usage_complete=len(known)==accounting['generation_slots_started'],
        elapsed_seconds=time.monotonic()-clock,finished_at_utc=dt.datetime.now(dt.timezone.utc).isoformat(),cost_usd=None,
        cost_note='Provider-reported tokens; no verified invoice or dollar conversion.',
        first_pass_usage_separate=plan['first_pass_usage_separate'])
    case._save(out/'result.json',result);case._save(out/'case-analysis.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index',type=Path,required=True);parser.add_argument('--case-id',required=True)
    parser.add_argument('--event-ids',nargs='+',required=True);parser.add_argument('--acquisitions',nargs='+',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--max-frames',type=int,default=4)
    parser.add_argument('--max-crops',type=int,default=4);parser.add_argument('--workers',type=int,default=2)
    args=parser.parse_args()
    result=inspect_parallel(args.index,args.case_id,args.acquisitions,args.out,event_ids=args.event_ids,
        max_frames=args.max_frames,max_crops=args.max_crops,workers=args.workers)
    print(json.dumps({'status':result['status'],**result['run']}))


if __name__=='__main__':main()
