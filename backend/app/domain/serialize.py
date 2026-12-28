"""Lossless JSON-compatible data converter for report/test adapters."""
from dataclasses import is_dataclass, fields
from datetime import date
from decimal import Decimal
from enum import Enum


def to_jsonable(value):
    if isinstance(value, Decimal):
        return format(value, ".2f")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, date):
        return value.isoformat()
    if is_dataclass(value):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, (tuple, list)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    return value
