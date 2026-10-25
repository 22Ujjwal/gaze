"""Publish reviewed comparison answers and accounting, without private provider traces.

The reference file is read only after inference and deterministic scoring. This
export adds presentation fields; it never changes answers, grades or prompts.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re

from scripts.benchmark_video import read, sha256_file
from scripts.export_case_inspection import public_recovery, usage as public_usage

ARMS = (("agentic", "direct_argon", "Direct Argon"),
        ("tracer", "tracer_argon", "Argon + TRACER"),
        ("tracer_recursive", "tracer_recursive", "Argon + TRACER + clip / frame inspection"))


def total(usage):
    values = usage or {}
    for key in ("total_token_count", "total_tokens"):
        if type(values.get(key)) is int and values[key] >= 0:
            return values[key]
    return None


def sum_known(*values):
    return sum(values) if all(type(value) is int for value in values) else None


def public_tools(calls):
    """Keep observable tool I/O only; omit provider credentials and local paths."""
    blocked = {"thought", "thoughts", "thought_signature", "signature", "api_key", "access_token", "headers", "authorization",
               "x_goog_api_key", "path", "file", "file_uri", "uri", "file_id", "interaction_id", "provider_id", "resource_name", "response_id"}

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items() if k.lower().replace('-', '_') not in blocked}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str):
            if re.search(r"AIza[\w-]{25,}|-----BEGIN .*PRIVATE KEY-----", value):
                raise ValueError("Potential secret in proposed publication.")
            if re.search(r"/(?:Users|home|tmp|var|private)/|[A-Za-z]:\\|(?:gs|s3|file)://|"
                         r"https://(?:generativelanguage|storage)\.googleapis\.com/|\b(?:files|interactions)/[\w-]+|"
                         r"[?&](?:X-Amz-Signature|X-Goog-Signature|access_token)=", value, re.I):
                return "[private artifact reference omitted]"
        return value
    return clean(calls)


def pick(value, keys):
    return {key: value[key] for key in keys if key in value}


def public_accounting(value):
    return {**pick(value, ('model_calls', 'models_served', 'elapsed_seconds', 'cost_usd')),
            'usage': public_usage(value.get('usage'))}


def public_extension(value):
    result = pick(value, ('inspection_sha256', 'composition_sha256', 'note'))
    result['segments'] = [pick(row, ('sha256', 'start_seconds', 'end_seconds', 'source_start_seconds', 'source_end_seconds')) for row in value.get('segments', [])]
    result['preparation'] = pick(value['preparation'], ('model_requested', 'scored', 'generation_slots_started', 'reported_tokens',
        'usage_complete', 'elapsed_seconds', 'started_at_utc', 'finished_at_utc', 'cost_usd', 'cost_note'))
    result['first_pass_usage_separate'] = public_usage(value.get('first_pass_usage_separate'))
    prior = value.get('first_pass_prior_attempts_separate')
    result['first_pass_prior_attempts_separate'] = [{**pick(row, ('status', 'model_returned', 'elapsed_seconds', 'navigation_calls', 'created_at_utc')),
        'usage': public_usage(row.get('usage'))} for row in prior] if isinstance(prior, list) else None
    result['recovery'] = public_recovery(value.get('recovery'))
    return result


def public_reference_review(value):
    result = pick(value, ('schema_version', 'prepared_at_utc', 'status', 'reviewer', 'source_url', 'scope',
                         'selection_limit', 'method', 'questions_sha256', 'references_sha256'))
    result['source_files'] = [pick(row, ('status', 'sha256', 'duration_seconds', 'source_offset_seconds')) for row in value.get('source_files', [])]
    result['items'] = [{**pick(row, ('id', 'answer', 'reason')),
        'evidence': [pick(item, ('local_seconds', 'original_seconds', 'montage_seconds', 'frame_sha256')) for item in row.get('evidence', [])]}
        for row in value.get('items', [])]
    return result


def public_paper(value):
    result = pick(value, ('schema_version', 'kind', 'title', 'source', 'version', 'citation_section', 'metric',
                         'caveats', 'api_tokens', 'api_cost_usd', 'verified_at_utc'))
    result['dataset'] = pick(value.get('dataset', {}), ('name', 'questions', 'patient_stays', 'video_hours', 'evidence', 'answer_placements', 'raw_inputs_public'))
    result['results'] = [pick(row, ('system', 'backbone', 'video', 'ehr', 'cross_modal', 'overall')) for row in value.get('results', [])]
    return result


def export(run, score_path, references, reference_review, paper_path, out, *, reviewed=False,
           study_id=None, title=None, public_base=None):
    if not reviewed:
        raise ValueError("Review the public-source outputs before explicit publication.")
    run, out = Path(run), Path(out)
    if out.exists():
        raise ValueError("Use a new publication directory.")
    plan, score, gold = read(run/'plan.json'), read(score_path), read(references)
    review, paper = read(reference_review), read(paper_path)
    duration = plan['manifest']['source'].get('duration_seconds')
    question_count = len(plan['manifest']['questions'])
    if type(duration) not in {int, float} or not math.isfinite(duration) or duration <= 0 or question_count < 1:
        raise ValueError('Publication requires the measured source duration and at least one frozen question.')
    study_id = study_id if study_id is not None else f"recorded-video-{plan['manifest_sha256'][:12]}"
    title = title if title is not None else 'Recorded video · three approaches'
    public_base = public_base if public_base is not None else f'/benchmark/{study_id}'
    if not isinstance(study_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', study_id):
        raise ValueError('Study ID must be a short URL-safe identifier.')
    if not isinstance(title, str) or not title.strip() or len(title) > 300:
        raise ValueError('Title must be nonempty and at most 300 characters.')
    if not isinstance(public_base, str) or not re.fullmatch(r'/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*', public_base):
        raise ValueError('Public base must be a root-relative directory without traversal, query or trailing slash.')
    if (score['status'] != 'completed' or score['manifest_sha256'] != plan['manifest_sha256']
            or sha256_file(references) != plan['manifest']['references_sha256']
            or review['references_sha256'] != sha256_file(references)
            or score['references_sha256'] != sha256_file(references)
            or set(score['trials']) != {arm for arm, _, _ in ARMS}):
        raise ValueError("Publication requires complete scored arms and the frozen reference key.")
    build = total(score['build_accounting']['usage'])
    extension = score['extension_accounting']['tracer_recursive']
    preparation = extension['preparation']
    prep = preparation['reported_tokens'] if preparation['usage_complete'] else None
    first = total(extension.get('first_pass_usage_separate'))
    prior_attempts = extension.get('first_pass_prior_attempts_separate')
    prior_totals = [total(row.get('usage')) for row in prior_attempts or []]
    prior_unknown = sum(value is None for value in prior_totals) if isinstance(prior_attempts, list) else None
    prior_known = sum(value for value in prior_totals if value is not None)
    prior_total = prior_known if prior_unknown == 0 else None
    assets, rows = {}, []
    for arm, public_id, label in ARMS:
        answering = total(score['question_accounting'][arm]['usage'])
        questions = []
        if len(score['trials'][arm]) != len(plan['manifest']['questions']):
            raise ValueError('Missing scored questions.')
        for question, trial in zip(plan['manifest']['questions'], score['trials'][arm]):
            if trial['item_id'] != question['id']:
                raise ValueError("Question/score order mismatch.")
            folder = run/f"q{question['id']}"/arm
            outcome = read(folder/'outcome.json')
            if outcome.get('answer', '') != trial['raw_text']:
                raise ValueError('Saved answer differs from scored answer.')
            calls = public_tools(outcome.get('agent', {}).get('tool_calls', []))
            trace = {'question': question, 'prompt': (folder/'prompt.txt').read_text(),
                     'answer': trial['raw_text'], 'status': outcome['status'],
                     'usage': public_usage(trial.get('usage')), 'models_served': trial.get('models_served'),
                     'elapsed_seconds': trial.get('elapsed_seconds'), 'tool_calls': calls,
                     'navigation_calls': (outcome.get('provider') or {}).get('navigation_calls'),
                     'source_clock': f'This benchmark uses {duration:g} seconds of input video. Map these seconds through the recorded composition segments to the original source clock.'}
            if (folder/'system-prompt.txt').exists():
                trace['system_prompt'] = (folder/'system-prompt.txt').read_text()
            trace_name = f"q{question['id']}-{public_id}.json"
            assets[trace_name] = public_tools(trace)
            steps = [{'type': c.get('name', 'tool'), 'summary': 'Saved tool input and output.',
                      **({'input': c['arguments']} if 'arguments' in c else {'input': c['args']} if 'args' in c else {}),
                      **({'output': c['response']} if 'response' in c else {})} for c in calls]
            if not calls:
                if arm == 'agentic' and type(trace['navigation_calls']) is int:
                    steps = [{'type': 'agentic video navigation', 'summary': f"{trace['navigation_calls']} provider navigation calls; raw reasoning and opaque provider fields are not published."}]
                else:
                    steps = [{'type': 'No recorded tool calls', 'summary': 'No observable tool calls are present in this saved answer. No navigation has been inferred.'}]
            questions.append({'id': question['id'], 'question': question['question'], 'options': question['options'],
                'answer': trial['raw_text'], 'reference': f"{gold[str(question['id'])]}. {question['options'][gold[str(question['id'])]]}",
                'correct': trial['is_correct'], 'citations': [], 'trace_href': f"{public_base}/{trace_name}",
                'trace': steps, 'usage': {'total_tokens': total(trial.get('usage')), 'provider_counters': public_usage(trial.get('usage'))}})
        index_tokens = 0 if arm == 'agentic' else build
        recursive_tokens = prep if arm == 'tracer_recursive' else 0
        # Source-selection discovery was shared by all arms; do not charge only C.
        current_components = (answering, index_tokens, recursive_tokens, first)
        all_tokens = sum_known(*current_components, prior_total)
        usage = {'answer_tokens': answering, 'index_tokens': index_tokens,
                 'recursive_preparation_tokens': recursive_tokens,
                 'first_pass_selection_tokens': first, 'total_tokens': all_tokens,
                 'prior_attempt_tokens': prior_total, 'prior_attempt_unknown_count': prior_unknown,
                 'reported_component_tokens': sum(value for value in current_components if type(value) is int) + prior_known,
                 'historical_attempts_complete': prior_unknown == 0,
                 'accounting_complete': all_tokens is not None,
                 'elapsed_seconds': score['question_accounting'][arm]['elapsed_seconds'],
                 'cost_usd': None,
                 'note': 'Total includes shared whole-source selection and recorded prior discovery attempts, allocated once per arm. Unknown usage makes total unknown; reported_component_tokens is only the known subtotal. Answer wall time excludes preparation. Provider counters, not an invoice.'}
        rows.append({'id': public_id, 'label': label, 'status': 'completed',
            'score': {'correct': sum(q['correct'] for q in questions), 'total': len(questions)},
            'result_summary': f"Same {question_count} frozen question{'s' if question_count != 1 else ''} and {duration:g} seconds of source content.",
            'caveat': 'Fixed option order and no EHR. Compute and video encoding differ; the reference-review method is recorded in provenance.',
            'usage': usage, 'evidence_href': f'{public_base}/provenance.json', 'questions': questions})
    rows.insert(2, {'id': 'paper_context', 'label': 'Original TRACER paper', 'status': 'paper_context',
                   'score': None, 'result_summary': 'Published accuracy: 61.0% TRACER vs 49.3% long-context with the same Gemini 3.1 Flash Lite backbone; best TRACER 76.9% uses Gemini 3.5 Flash.',
                   'caveat': 'TRAJECTORY-144: 144 questions, 2 ICU patients, 264 hours + EHR. Different inputs/models; not one of our paired arms.',
                   'usage': {}, 'evidence_href': paper['source'], 'questions': []})
    assets['provenance.json'] = {'source': pick(plan['manifest']['source'], ('url', 'sha256', 'duration_seconds', 'media_kind')),
        'manifest_sha256': plan['manifest_sha256'], 'references_sha256': score['references_sha256'],
        'upstream_revision': plan['upstream_revision'], 'model_requested': plan['model_requested'],
        'extension_accounting': public_extension(extension), 'build_accounting': public_accounting(score['build_accounting']),
        'question_accounting': {arm: public_accounting(score['question_accounting'][arm]) for arm, _, _ in ARMS}, 'reference_review': public_reference_review(review),
        'limitations': plan['limitations'], 'publication_review': 'AI-assisted source/output review, not clinician validation.',
        'paper': public_paper(paper)}
    comparison = {'id': study_id, 'title': title.strip(),
        'source_label': f'Recorded video · {duration:g} seconds of input', 'paired':True,
        'question_count': question_count, 'reference_status':'References frozen before answering; review method and limitations are recorded in provenance',
        'rows':rows}
    assets['comparison.json'] = comparison
    serialized = {name: json.dumps(public_tools(data), indent=2, ensure_ascii=False, allow_nan=False)+'\n' for name, data in assets.items()}
    out.mkdir(parents=True)
    for name, text in serialized.items():
        (out/name).write_text(text)
    return public_tools(comparison)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('run','score','references','reference-review','paper','out'):
        p.add_argument('--'+name, required=True, type=Path)
    p.add_argument('--reviewed', action='store_true')
    for name in ('study-id', 'title', 'public-base'):
        p.add_argument('--'+name)
    a=p.parse_args()
    export(a.run,a.score,a.references,a.reference_review,a.paper,a.out,reviewed=a.reviewed,
           study_id=a.study_id, title=a.title, public_base=a.public_base)
