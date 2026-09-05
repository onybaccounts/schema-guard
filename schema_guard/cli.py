from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .schema import Issue, Schema, load_schema, validate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='schema-guard',
        description='Validate model JSONL rows and quarantine failures.',
    )
    parser.add_argument('responses', type=Path)
    parser.add_argument('--schema', required=True, type=Path)
    parser.add_argument('--quarantine', type=Path, default=Path('quarantine.sqlite3'))
    parser.add_argument('--clean', type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args.responses, args.schema, args.quarantine, args.clean)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f'guard: {exc}', file=sys.stderr)
        return 2


def run(
    responses: Path,
    schema_path: Path,
    quarantine: Path,
    clean: Path | None = None,
) -> int:
    schema = load_schema(schema_path)
    quarantine.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(quarantine)
    clean_handle = None
    checked = 0
    kept = 0
    failed = 0
    try:
        _init_store(conn)
        if clean is not None:
            clean_handle = clean.open('w', encoding='utf-8')
        with responses.open('r', encoding='utf-8') as source:
            for line_no, line in enumerate(source, start=1):
                raw = line.rstrip()
                if not raw:
                    continue
                checked += 1
                issues = _row_issues(raw, schema)
                if issues:
                    failed += 1
                    _record(conn, line_no, issues, raw)
                else:
                    kept += 1
                    if clean_handle is not None:
                        print(raw, file=clean_handle)
        conn.commit()
    finally:
        conn.close()
        if clean_handle is not None:
            clean_handle.close()
    print(f'checked={checked} clean={kept} quarantined={failed} store={quarantine}')
    return 1 if failed else 0


def _init_store(conn: sqlite3.Connection) -> None:
    conn.execute(
        '''
        CREATE TABLE IF NOT EXISTS quarantine (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            line_no INTEGER NOT NULL,
            reason TEXT NOT NULL,
            raw TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        '''
    )


def _row_issues(raw: str, schema: Schema) -> tuple[Issue, ...]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        return (Issue('$', f'invalid json: {exc.msg}'),)
    return validate(value, schema).issues


def _record(conn: sqlite3.Connection, line_no: int, issues: tuple[Issue, ...], raw: str) -> None:
    reason = '; '.join(f'{issue.path}: {issue.message}' for issue in issues)
    conn.execute(
        'INSERT INTO quarantine(line_no, reason, raw) VALUES (?, ?, ?)',
        (line_no, reason, raw),
    )
