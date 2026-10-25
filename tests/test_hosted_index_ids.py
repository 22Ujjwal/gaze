"""Format-only index recovery preserves observations and rejects ambiguity."""
import copy
import hashlib
import json
import re

import pytest

from scripts.hosted_workflow import validate_whole
from test_hosted_workflow import index


LONG_ID = 'event-' + 'technical-identifier-' * 3


def canonical(identifier):
    return identifier[:23].rstrip('-') + '-' + hashlib.sha256(identifier.encode()).hexdigest()[:16]


def test_overlength_id_is_stable_disclosed_and_preserves_every_other_field():
    data = index()
    data['events'][0]['id'] = LONG_ID
    raw = json.dumps(data)
    expected = copy.deepcopy(data)
    expected['events'][0]['id'] = canonical(LONG_ID)

    parsed, repairs = validate_whole(raw, 40.)
    assert parsed == expected
    assert json.loads(raw) == data
    assert validate_whole(raw, 40.) == (parsed, repairs)
    assert re.fullmatch(r'[a-z][a-z0-9-]{0,39}', parsed['events'][0]['id'])
    assert repairs == [{'path': 'events.0.id', 'raw_value': LONG_ID,
                        'normalized_value': canonical(LONG_ID),
                        'rule': 'shorten_overlength_id_sha256_v1'}]
    assert validate_whole(json.dumps(parsed), 40.) == (parsed, [])


def test_long_thread_id_updates_only_exact_known_references():
    data = index()
    data['patient_threads'] = [{'id': LONG_ID, 'label': 'Thread',
                                'continuity_basis': 'Same recording.', 'summary': LONG_ID}]
    data['chapters'][0]['thread_ids'] = [LONG_ID]
    data['events'][0]['thread_id'] = LONG_ID
    data['events'][0]['summary'] = LONG_ID
    data['chapters'][0]['id'] = 'chapter-' + LONG_ID

    parsed, repairs = validate_whole(json.dumps(data), 40.)
    assert parsed['patient_threads'][0]['id'] == canonical(LONG_ID)
    assert parsed['chapters'][0]['thread_ids'] == [canonical(LONG_ID)]
    assert parsed['events'][0]['thread_id'] == canonical(LONG_ID)
    assert parsed['events'][1]['thread_id'] is None
    assert parsed['patient_threads'][0]['summary'] == LONG_ID
    assert parsed['events'][0]['summary'] == LONG_ID
    assert parsed['chapters'][0]['id'] == canonical('chapter-' + LONG_ID)
    assert {repair['path'] for repair in repairs} == {
        'patient_threads.0.id', 'chapters.0.id', 'chapters.0.thread_ids.0', 'events.0.thread_id'}


def test_different_long_ids_with_same_prefix_remain_distinct():
    data = index()
    data['events'][0]['id'] = LONG_ID + 'a'
    data['events'][1]['id'] = LONG_ID + 'b'
    parsed, _ = validate_whole(json.dumps(data), 40.)
    assert parsed['events'][0]['id'] != parsed['events'][1]['id']
    assert parsed['events'][0]['id'].split('-')[:-1] == parsed['events'][1]['id'].split('-')[:-1]


@pytest.mark.parametrize('other_id', [LONG_ID, canonical(LONG_ID)])
def test_duplicate_or_collision_is_rejected_in_either_order(other_id):
    for first, second in ((LONG_ID, other_id), (other_id, LONG_ID)):
        data = index()
        data['events'][0]['id'] = first
        data['events'][1]['id'] = second
        with pytest.raises(ValueError, match='Duplicate or colliding'):
            validate_whole(json.dumps(data), 40.)


@pytest.mark.parametrize('change', ['unknown_reference', 'invalid_id', 'time', 'unknown_category', 'extra_key'])
def test_id_repair_does_not_hide_nonformat_errors(change):
    data = index()
    data['events'][0]['id'] = LONG_ID
    if change == 'unknown_reference':
        data['events'][0]['thread_id'] = LONG_ID
    elif change == 'invalid_id':
        data['events'][1]['id'] = 'Invalid_' + LONG_ID
    elif change == 'time':
        data['events'][0]['end_seconds'] = 1000.
    elif change == 'unknown_category':
        data['events'][0]['category'] = 'made_up'
    else:
        data['events'][0]['unexpected'] = 'Not part of schema.'
    with pytest.raises(ValueError):
        validate_whole(json.dumps(data), 40.)


def test_valid_short_ids_are_unchanged():
    data = index()
    assert validate_whole(json.dumps(data), 40.) == (data, [])
