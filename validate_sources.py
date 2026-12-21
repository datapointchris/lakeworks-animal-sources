"""Validate every source spec before it can break a pipeline at runtime.

Without this, a malformed spec fails inside a Glue job — minutes into a run, in a CloudWatch log,
with a KeyError that names a dictionary rather than a file. Every failure below is one a person can
fix from the message alone.

The schema lives here rather than in the platform library while one domain reads it, because a
shared copy is a dependency to keep in step and a second place for the schema to break. These
tables are the extraction point once a second domain needs the same schema.
"""

import pathlib
import sys

import yaml

ADAPTERS = {'socrata', 'opendatasoft', 'arcgis', 'ckan', 'http_file', 'api_oauth2'}
SHAPES = {'two_feed', 'one_row'}
WATERMARK_STRATEGIES = {'field', 'full_snapshot', 'manifest'}

# Every top-level key a spec may carry. A required key maps to what it must hold, which the
# validator prints when a spec lacks it. An optional key maps to None. A key outside this table is
# refused, so a misspelt key fails rather than being silently ignored.
SPEC_KEYS: dict[str, str | None] = {
    'source_id': '`<domain>.<file stem>`',
    'domain': 'the lakeworks domain',
    'adapter': f'one of {sorted(ADAPTERS)}',
    'enabled': 'whether conform takes the source',
    'endpoint': "the portal's base URL",
    # Dataset ids resolved at runtime is the rule; a pinned id fails as an empty result rather than
    # an error, so the pipeline stays green while the table stops growing.
    'discovery': 'a block naming each feed as the catalog lists it — dataset ids are never pinned',
    'watermark': f'a block with `strategy` set to one of {sorted(WATERMARK_STRATEGIES)}',
    'schedule': None,
    'shape': f'one of {sorted(SHAPES)}',
    'join_key': None,
    'mapping': 'a block with one entry per feed',
    'contract': None,
    'notes': None,
}
REQUIRED = tuple(key for key, expected in SPEC_KEYS.items() if expected is not None)


def check(path: pathlib.Path) -> list[str]:
    """Validate one spec.

    Args:
        path: The YAML file to check.

    Returns:
        Human-readable problems. Empty when the spec is valid.
    """
    try:
        spec = yaml.safe_load(path.read_text())
    except yaml.YAMLError as err:
        return [f'not parseable as YAML: {err}']

    if not isinstance(spec, dict):
        return ['top level is not a mapping']

    problems = [f'missing required key `{key}` — expected {SPEC_KEYS[key]}' for key in REQUIRED if key not in spec]
    problems += [f'unknown key `{key}` — expected one of {list(SPEC_KEYS)}' for key in spec if key not in SPEC_KEYS]
    if problems:
        return problems

    if spec['adapter'] not in ADAPTERS:
        problems.append(f'unknown adapter `{spec["adapter"]}` — expected one of {sorted(ADAPTERS)}')

    if spec['shape'] not in SHAPES:
        problems.append(f'unknown shape `{spec["shape"]}` — expected one of {sorted(SHAPES)}')

    if spec['source_id'] != f'{spec["domain"]}.{path.stem}':
        problems.append(f'source_id `{spec["source_id"]}` does not match `{spec["domain"]}.{path.stem}`')

    watermark = spec['watermark']
    strategies = sorted(WATERMARK_STRATEGIES)
    if not isinstance(watermark, dict):
        problems.append(f'`watermark` is {type(watermark).__name__} — expected a block with `strategy` set to one of {strategies}')
    elif 'strategy' not in watermark:
        problems.append(f'`watermark` block has no `strategy` — expected `watermark.strategy` set to one of {strategies}')
    elif watermark['strategy'] not in WATERMARK_STRATEGIES:
        problems.append(f'watermark.strategy `{watermark["strategy"]}` — expected one of {strategies}')

    # A two-feed source needs a join key, and a one-row source must not carry one. Either mistake
    # produces a cross join or a silently dropped half of the data rather than an error.
    if spec['shape'] == 'two_feed' and 'join_key' not in spec:
        problems.append('shape is two_feed but no join_key is declared')
    if spec['shape'] == 'one_row' and 'join_key' in spec:
        problems.append('shape is one_row but a join_key is declared — it would never be used')

    contract = spec.get('contract')
    if contract is not None and not (path.parent / str(contract)).is_file():
        problems.append(f'contract `{contract}` names no file in this repo')

    if not isinstance(spec['mapping'], dict):
        problems.append(f'`mapping` is {type(spec["mapping"]).__name__} — expected a block with one entry per feed')
        return problems

    join_key = spec.get('join_key') if spec['shape'] == 'two_feed' else None
    for feed, mapping in spec['mapping'].items():
        if not isinstance(mapping, dict):
            problems.append(
                f'`mapping.{feed}` is {type(mapping).__name__} — expected a block mapping each domain column to its source column'
            )
            continue
        if not mapping:
            problems.append(f'mapping.{feed} is empty')
            continue
        if 'animal_id' not in mapping:
            problems.append(f'mapping.{feed} has no animal_id — nothing downstream can key on it')
        if join_key is not None and join_key not in mapping:
            problems.append(f'join_key `{join_key}` is not a domain column in mapping.{feed} — conform joins after renaming')

    return problems


def main() -> int:
    specs = sorted(pathlib.Path(__file__).parent.glob('*.yml'))
    if not specs:
        print('no source specs found', file=sys.stderr)
        return 1

    failed = 0
    for path in specs:
        if problems := check(path):
            failed += 1
            for problem in problems:
                print(f'{path.name}: {problem}', file=sys.stderr)
        else:
            print(f'{path.name}: ok')

    print(f'\n{len(specs) - failed}/{len(specs)} specs valid')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
