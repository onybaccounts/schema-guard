# schema-guard

Model responses are JSONL until one malformed row takes down a downstream job. This guard checks each response against a small JSON schema and moves failures into SQLite instead of dropping context.

## Behavior

- Reads JSONL line by line; blank lines are ignored.
- Supports object, array, string, number, integer, boolean, and null types.
- Honors required, properties, additionalProperties, items, enum, minLength, maxLength, minimum, maximum, and pattern.
- Invalid JSON is quarantined with the parser message.
- Valid rows can be written to a clean JSONL file with --clean.
- Quarantine rows keep line number, reason, raw text, and insert timestamp.
- Exit code is 1 when anything is quarantined, 0 when the file is clean, 2 on setup errors.

## Usage

```sh
python -m schema_guard responses.jsonl --schema out.schema.json --quarantine quarantine.sqlite3 --clean clean.jsonl
```

Schema files are plain JSON. The validator covers the common response shapes without fetching remote references.

## Notes

- No remote schema fetching; the file you pass is the file used.
- Pattern checks use Python regular expressions.
- Quarantine storage is append-only by convention; the table is created on first run.
- The tool validates shape and scalar bounds, not semantic model quality.

## Tests

```sh
python -m unittest discover -s tests
```
