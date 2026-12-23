"""The validator refuses each malformed spec, and every problem it prints names the key to edit.

The committed specs have no case here, because `validate_sources.py` itself checks every one, in
`task test` and in CI. Most refusals come from source-spec.schema.json, so each case pins a rule
that conform's code depends on rather than jsonschema itself.
"""

import copy

import pytest
import yaml

from validate_sources import check

VALID = {
    'source_id': 'animal.demo',
    'domain': 'animal',
    'adapter': 'socrata',
    'enabled': True,
    'endpoint': 'https://data.example.org',
    'discovery': {'by_title': {'intake': 'Intakes', 'outcome': 'Outcomes'}},
    'watermark': {'strategy': 'field', 'field': 'DateTime'},
    'shape': 'two_feed',
    'join_key': 'animal_id',
    'mapping': {
        'intake': {'animal_id': 'Animal ID', 'event_at': 'DateTime'},
        'outcome': {'animal_id': 'Animal ID', 'event_at': 'DateTime'},
    },
}

ONE_ROW_MAPPING = {
    'combined': {
        'animal_id': 'Animal ID',
        'intake_at': 'Intake Date',
        'outcome_at': 'Outcome Date',
        'intake_type_raw': 'Intake Type',
        'intake_condition_raw': 'Intake Condition',
        'outcome_type_raw': 'Outcome Type',
        'outcome_subtype_raw': 'Outcome Subtype',
    },
}


def _drop(key):
    return lambda spec: spec.pop(key)


def _set(key, value):
    return lambda spec: spec.__setitem__(key, value)


def _drop_column(feed, column):
    return lambda spec: spec['mapping'][feed].pop(column)


def _rename_feed(old, new):
    return lambda spec: spec['mapping'].__setitem__(new, spec['mapping'].pop(old))


def _one_row(spec):
    spec['shape'] = 'one_row'
    spec.pop('join_key')
    spec['mapping'] = copy.deepcopy(ONE_ROW_MAPPING)


def _one_row_with_join_key(spec):
    _one_row(spec)
    spec['join_key'] = 'animal_id'


def _one_row_without(column):
    def mutate(spec):
        _one_row(spec)
        spec['mapping']['combined'].pop(column)

    return mutate


# Each mutation breaks one rule. A rule can yield two problems, as a renamed feed is both missing
# and unknown, so the test holds every problem to naming the key.
REFUSALS = [
    pytest.param(_drop('endpoint'), 'endpoint', id='missing-required-key'),
    pytest.param(_set('contracts', 'contracts/intake.yaml'), 'contracts', id='unknown-key'),
    pytest.param(_set('shape', 'three_feed'), 'shape', id='unknown-shape'),
    pytest.param(_set('enabled', 'yes'), 'enabled', id='enabled-not-boolean'),
    pytest.param(_set('source_id', 'animal.other'), 'source_id', id='source-id-mismatch'),
    pytest.param(_drop('join_key'), 'join_key', id='two-feed-without-join-key'),
    pytest.param(_one_row_with_join_key, 'join_key', id='one-row-with-join-key'),
    pytest.param(_set('join_key', 'name'), 'join_key', id='join-key-not-mapped'),
    pytest.param(_set('contract', 'contracts/missing.yaml'), 'contract', id='contract-names-no-file'),
    pytest.param(_set('mapping', [{'animal_id': 'Animal ID'}]), 'mapping', id='mapping-not-a-block'),
    pytest.param(_rename_feed('intake', 'intakes'), 'intake', id='feed-named-intakes'),
    pytest.param(_drop_column('outcome', 'event_at'), 'event_at', id='two-feed-feed-without-event-at'),
    pytest.param(_one_row_without('outcome_at'), 'outcome_at', id='one-row-feed-without-outcome-at'),
    pytest.param(_drop_column('intake', 'animal_id'), 'animal_id', id='no-animal-id'),
]


@pytest.mark.parametrize(('mutate', 'names'), REFUSALS)
def test_refuses_a_broken_spec_naming_its_key(tmp_path, mutate, names):
    spec = copy.deepcopy(VALID)
    mutate(spec)
    path = tmp_path / 'demo.yml'
    path.write_text(yaml.safe_dump(spec))

    problems = check(path)

    assert problems
    assert all(names in problem for problem in problems), problems
