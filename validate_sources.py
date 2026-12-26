"""Validate every source spec against source-spec.schema.json before it can break a pipeline at runtime.

Without this, a malformed spec fails inside a Glue job — minutes into a run, in a CloudWatch log,
with a KeyError that names a dictionary rather than a file. Every failure below names the file and
the key to edit.

The schema file is the format, and lakeworks-animal-conform validates against the same file. So
this script adds only what a schema cannot see: the spec's own file name, another file, and one
key's value looked up among another key's keys.
"""

import json
import pathlib
import sys

import jsonschema
import yaml

SCHEMA_FILE = pathlib.Path(__file__).parent / 'source-spec.schema.json'
SCHEMA = json.loads(SCHEMA_FILE.read_text())
jsonschema.Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)


def describe(error: jsonschema.ValidationError) -> str:
    """Word one schema error as the key to edit, then what is wrong with it.

    Args:
        error: One error from validating a spec against the schema.

    Returns:
        `<key path>: <problem>`, or the problem alone where it concerns the whole spec.
    """
    message = error.message
    # jsonschema words a failed `not` as "should not be valid under {}", so a forbidden key carries
    # its reason as its description.
    if error.validator == 'not' and isinstance(error.schema, dict) and 'description' in error.schema:
        message = error.schema['description']
    where = error.json_path.removeprefix('$').removeprefix('.')
    return f'{where}: {message}' if where else message


def beyond_the_schema(path: pathlib.Path, spec: dict) -> list[str]:
    """Check what JSON Schema cannot express about a spec.

    Each check reads a value only where its type matches the schema's, so a value that the schema
    already refuses gets no second problem here.

    Args:
        path: The spec's file. The checks read its name and its directory.
        spec: The parsed spec.

    Returns:
        Human-readable problems. Empty when none of the checks fails.
    """
    problems = []

    domain, source_id = spec.get('domain'), spec.get('source_id')
    if isinstance(domain, str) and isinstance(source_id, str) and source_id != f'{domain}.{path.stem}':
        problems.append(f'source_id: `{source_id}` does not match `{domain}.{path.stem}`, from the file name')

    contract = spec.get('contract')
    if isinstance(contract, str) and not (path.parent / contract).is_file():
        problems.append(f'contract: `{contract}` names no file')

    # Conform joins a two_feed source's feeds after renaming, so the join key is a domain column.
    join_key, mapping = spec.get('join_key'), spec.get('mapping')
    if spec.get('shape') == 'two_feed' and isinstance(join_key, str) and isinstance(mapping, dict):
        for feed, columns in mapping.items():
            if isinstance(columns, dict) and join_key not in columns:
                problems.append(f'mapping.{feed}: join_key `{join_key}` is not one of its domain columns')

    return problems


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

    problems = [describe(error) for error in sorted(VALIDATOR.iter_errors(spec), key=lambda error: error.json_path)]
    if isinstance(spec, dict):
        problems += beyond_the_schema(path, spec)
    return problems


def main() -> int:
    root = pathlib.Path(__file__).parent
    specs = sorted(root.glob('*.yml'))
    if not specs:
        # The root also holds .yaml config files, so a .yaml file there is no evidence of a misnamed
        # spec, and the message names the check for a deleted spec rather than guessing a cause.
        print(
            f'no source specs: no *.yml file in {root}\n'
            f'A spec is one <shelter>.yml there, in the format {SCHEMA_FILE.name} declares. A .yaml file is never read.\n'
            f"List the specs deleted from this checkout: git -C {root} log --diff-filter=D --name-only --format=%h -- ':(glob)*.yml'\n"
            f'Restore one from the commit printed above it: git -C {root} checkout <commit>^ -- <shelter>.yml',
            file=sys.stderr,
        )
        return 1

    failed = 0
    for path in specs:
        if problems := check(path):
            failed += 1
            for problem in problems:
                print(f'{path.name}: {problem}', file=sys.stderr)
        else:
            print(f'{path.name}: ok')

    print(f'\n{len(specs) - failed}/{len(specs)} specs valid against {SCHEMA_FILE.name} schema_version {SCHEMA["schema_version"]}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
