"""
Lightweight output validation. For the default schema we validate against the
CandidateProfile pydantic model (re-parsing the dict catches type errors).
For custom-config projections we build a minimal jsonschema-style check from
the field specs (required + type) since the shape is dynamic.
"""
from __future__ import annotations
from typing import Any, Dict, List

from .models import CandidateProfile


class ValidationError(Exception):
    pass


def validate_default(output: Dict[str, Any]) -> None:
    try:
        CandidateProfile(**output)
    except Exception as e:
        raise ValidationError(f"Default schema validation failed: {e}")


_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "string[]": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
    "number": lambda v: isinstance(v, (int, float)),
}


def validate_against_config(output: Dict[str, Any], config: Dict[str, Any]) -> None:
    errors: List[str] = []
    for field_spec in config.get("fields", []):
        path = field_spec["path"]
        required = field_spec.get("required", False)
        expected_type = field_spec.get("type")

        if path not in output:
            if required:
                errors.append(f"required field '{path}' missing from output")
            continue

        value = output[path]
        if value is None:
            if required:
                errors.append(f"required field '{path}' is null")
            continue

        if expected_type and expected_type in _TYPE_CHECKS:
            if not _TYPE_CHECKS[expected_type](value):
                errors.append(f"field '{path}' expected type {expected_type}, got {type(value).__name__}")

    if errors:
        raise ValidationError("Config schema validation failed: " + "; ".join(errors))
