import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from schema_guard.cli import run
from schema_guard.schema import Schema, load_schema, validate


def sample_schema() -> Schema:
    return Schema(
        kind='object',
        required=('id', 'output'),
        properties={
            'id': Schema(kind='string', min_length=1),
            'output': Schema(kind='string'),
            'score': Schema(kind='number', minimum=0, maximum=1),
        },
        additional_properties=False,
    )


class SchemaTest(unittest.TestCase):
    def test_accepts_valid_payload(self):
        result = validate({'id': 'r1', 'output': 'ok', 'score': 0.5}, sample_schema())
        self.assertTrue(result.ok)
        self.assertEqual(result.issues, ())

    def test_reports_missing_and_extra_fields(self):
        result = validate({'id': '', 'extra': 1}, sample_schema())
        self.assertFalse(result.ok)
        paths = {issue.path for issue in result.issues}
        self.assertIn('$.id', paths)
        self.assertIn('$.output', paths)
        self.assertIn('$.extra', paths)

    def test_rejects_pattern_and_length(self):
        schema = Schema(kind='string', min_length=3, pattern=r'^[a-z]+$')
        result = validate('A', schema)
        self.assertFalse(result.ok)
        messages = {issue.message for issue in result.issues}
        self.assertIn('string shorter than 3', messages)
        self.assertIn('string does not match pattern', messages)

    def test_loads_schema_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'schema.json'
            path.write_text(
                json.dumps(
                    {
                        'type': 'array',
                        'items': {'type': 'string', 'minLength': 2},
                    }
                ),
                encoding='utf-8',
            )
            schema = load_schema(path)
        self.assertEqual(schema.kind, 'array')
        self.assertIsNotNone(schema.items)
        self.assertEqual(schema.items.min_length, 2)


class CliTest(unittest.TestCase):
    def _write_schema(self, root: Path) -> Path:
        path = root / 'out.schema.json'
        path.write_text(
            json.dumps(
                {
                    'type': 'object',
                    'required': ['id', 'output'],
                    'properties': {
                        'id': {'type': 'string', 'minLength': 1},
                        'output': {'type': 'string'},
                    },
                    'additionalProperties': False,
                }
            ),
            encoding='utf-8',
        )
        return path

    def test_quarantines_bad_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = self._write_schema(root)
            responses = root / 'responses.jsonl'
            rows = [
                json.dumps({'id': 'r1', 'output': 'ok'}),
                json.dumps({'id': 'r2'}),
                'not json',
            ]
            responses.write_text('\n'.join(rows), encoding='utf-8')
            quarantine = root / 'quarantine.sqlite3'
            clean = root / 'clean.jsonl'
            with redirect_stdout(io.StringIO()):
                code = run(responses, schema_path, quarantine, clean)
            self.assertEqual(code, 1)
            self.assertEqual(clean.read_text(encoding='utf-8'), rows[0] + '\n')
            conn = sqlite3.connect(quarantine)
            try:
                count = conn.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0]
                reasons = [row[0] for row in conn.execute('SELECT reason FROM quarantine')]
            finally:
                conn.close()
            self.assertEqual(count, 2)
            self.assertTrue(any('$.output' in reason for reason in reasons))
            self.assertTrue(any('invalid json' in reason for reason in reasons))

    def test_clean_file_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = self._write_schema(root)
            responses = root / 'responses.jsonl'
            responses.write_text(json.dumps({'id': 'r1', 'output': 'ok'}), encoding='utf-8')
            with redirect_stdout(io.StringIO()):
                code = run(responses, schema_path, root / 'q.sqlite3')
            self.assertEqual(code, 0)


if __name__ == '__main__':
    unittest.main()
