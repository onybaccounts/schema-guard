from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Issue:
    path: str
    message: str


@dataclass(frozen=True)
class Schema:
    kind: str
    required: tuple[str, ...] = ()
    properties: dict[str, 'Schema'] = field(default_factory=dict)
    items: 'Schema | None' = None
    enum: tuple[Any, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    additional_properties: bool = True


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    issues: tuple[Issue, ...]


def load_schema(path: Path) -> Schema:
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('schema root must be an object')
    return _parse_schema(data, '$')


def _parse_schema(node: dict[str, Any], where: str) -> Schema:
    kind = node.get('type', 'object')
    if not isinstance(kind, str):
        raise ValueError(f'{where}: type must be a string')
    required = node.get('required', [])
    if not isinstance(required, list) or not all(isinstance(x, str) for x in required):
        raise ValueError(f'{where}: required must be a string array')
    props_node = node.get('properties', {})
    if not isinstance(props_node, dict):
        raise ValueError(f'{where}: properties must be an object')
    properties: dict[str, Schema] = {}
    for name, child in props_node.items():
        if not isinstance(name, str) or not isinstance(child, dict):
            raise ValueError(f'{where}: properties entries must be schemas')
        properties[name] = _parse_schema(child, f'{where}.properties.{name}')
    items_node = node.get('items')
    items = _parse_schema(items_node, f'{where}.items') if isinstance(items_node, dict) else None
    enum_node = node.get('enum', [])
    if not isinstance(enum_node, list):
        raise ValueError(f'{where}: enum must be an array')
    return Schema(
        kind=kind,
        required=tuple(required),
        properties=properties,
        items=items,
        enum=tuple(enum_node),
        minimum=_number(node.get('minimum')),
        maximum=_number(node.get('maximum')),
        min_length=_integer(node.get('minLength')),
        max_length=_integer(node.get('maxLength')),
        pattern=node.get('pattern') if isinstance(node.get('pattern'), str) else None,
        additional_properties=bool(node.get('additionalProperties', True)),
    )


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _integer(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def validate(value: Any, schema: Schema, where: str = '$') -> ValidationResult:
    issues: list[Issue] = []
    _check(value, schema, where, issues)
    return ValidationResult(not issues, tuple(issues))


def _check(value: Any, schema: Schema, where: str, issues: list[Issue]) -> None:
    if not _type_ok(value, schema.kind):
        issues.append(Issue(where, f'expected {schema.kind}'))
        return
    if schema.enum and value not in schema.enum:
        issues.append(Issue(where, 'value not in enum'))
    if isinstance(value, str):
        if schema.min_length is not None and len(value) < schema.min_length:
            issues.append(Issue(where, f'string shorter than {schema.min_length}'))
        if schema.max_length is not None and len(value) > schema.max_length:
            issues.append(Issue(where, f'string longer than {schema.max_length}'))
        if schema.pattern is not None:
            try:
                if re.search(schema.pattern, value) is None:
                    issues.append(Issue(where, 'string does not match pattern'))
            except re.error:
                issues.append(Issue(where, 'schema pattern is invalid'))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if schema.minimum is not None and value < schema.minimum:
            issues.append(Issue(where, f'number below {schema.minimum}'))
        if schema.maximum is not None and value > schema.maximum:
            issues.append(Issue(where, f'number above {schema.maximum}'))
    if isinstance(value, dict):
        for name in schema.required:
            if name not in value:
                issues.append(Issue(f'{where}.{name}', 'missing required property'))
        if not schema.additional_properties:
            for name in sorted(set(value) - set(schema.properties)):
                issues.append(Issue(f'{where}.{name}', 'additional property'))
        for name, child in schema.properties.items():
            if name in value:
                _check(value[name], child, f'{where}.{name}', issues)
    elif isinstance(value, list) and schema.items is not None:
        for index, item in enumerate(value):
            _check(item, schema.items, f'{where}[{index}]', issues)


def _type_ok(value: Any, kind: str) -> bool:
    if kind == 'object':
        return isinstance(value, dict)
    if kind == 'array':
        return isinstance(value, list)
    if kind == 'string':
        return isinstance(value, str)
    if kind == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == 'boolean':
        return isinstance(value, bool)
    if kind == 'null':
        return value is None
    return False
