"""
Projection layer: reshapes a CandidateProfile (canonical) into whatever
output schema a runtime config requests. This is the "configurable output"
required twist. No code changes needed to reshape output -- only the config.

Config shape (see example in assignment):
{
  "fields": [
    {"path": "full_name", "type": "string", "required": true},
    {"path": "primary_email", "from": "emails[0]", "type": "string", "required": true},
    {"path": "phone", "from": "phones[0]", "type": "string", "normalize": "E164"},
    {"path": "skills", "from": "skills[].name", "type": "string[]", "normalize": "canonical"}
  ],
  "include_confidence": true,
  "on_missing": "null"   # "null" | "omit" | "error"
}

If "from" is absent, "path" is used as the source path (identity mapping).
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional
import re

from .models import CandidateProfile
from .normalize import normalize_phone, normalize_skill


class ProjectionError(Exception):
    pass


def _get_path(obj: Any, path: str) -> Any:
    """
    Resolves a dotted/bracketed path against a dict-like structure.
    Supports: "a.b", "a[0]", "a[].b" (returns list of b for each item in a).
    """
    if path == "":
        return obj

    # handle "field[].subfield" -> list comprehension
    m = re.match(r"^([a-zA-Z_]+)\[\]\.(.+)$", path)
    if m:
        list_field, rest = m.groups()
        items = obj.get(list_field, []) if isinstance(obj, dict) else getattr(obj, list_field, [])
        return [_get_path(item if isinstance(item, dict) else item, rest) for item in items]

    # handle "field[idx]"
    m = re.match(r"^([a-zA-Z_]+)\[(\d+)\](\..+)?$", path)
    if m:
        list_field, idx, rest = m.groups()
        items = obj.get(list_field, []) if isinstance(obj, dict) else getattr(obj, list_field, [])
        idx = int(idx)
        if idx >= len(items):
            return None
        item = items[idx]
        if rest:
            return _get_path(item, rest.lstrip("."))
        return item

    # handle "field.subfield"
    if "." in path:
        head, rest = path.split(".", 1)
        sub = obj.get(head) if isinstance(obj, dict) else getattr(obj, head, None)
        if sub is None:
            return None
        return _get_path(sub, rest)

    # plain field
    return obj.get(path) if isinstance(obj, dict) else getattr(obj, path, None)


def _apply_normalize(value: Any, normalize: Optional[str]) -> Any:
    if value is None or normalize is None:
        return value
    if normalize.upper() == "E164":
        if isinstance(value, list):
            return [normalize_phone(v) for v in value]
        return normalize_phone(value)
    if normalize == "canonical":
        if isinstance(value, list):
            return [normalize_skill(v) for v in value]
        return normalize_skill(value)
    return value


def project(profile: CandidateProfile, config: Dict[str, Any]) -> Dict[str, Any]:
    """Applies a runtime config to reshape a canonical profile into the requested output."""
    profile_dict = profile.model_dump()
    on_missing = config.get("on_missing", "null")
    include_confidence = config.get("include_confidence", True)

    out: Dict[str, Any] = {}

    for field_spec in config.get("fields", []):
        out_path = field_spec["path"]
        src_path = field_spec.get("from", out_path)
        normalize = field_spec.get("normalize")
        required = field_spec.get("required", False)

        value = _get_path(profile_dict, src_path)
        value = _apply_normalize(value, normalize)

        is_missing = value is None or value == [] or value == ""

        if is_missing:
            if required and on_missing == "error":
                raise ProjectionError(f"Required field '{out_path}' is missing (source path '{src_path}')")
            if on_missing == "omit":
                continue
            # default: null
            out[out_path] = None
        else:
            out[out_path] = value

    if include_confidence:
        out["overall_confidence"] = profile_dict.get("overall_confidence")
        # per-skill confidences already included if skills field was selected with sub-objects;
        # for simple "skills" name-only projections we still expose the aggregate above.

    out["candidate_id"] = profile_dict.get("candidate_id")
    return out


def default_projection(profile: CandidateProfile) -> Dict[str, Any]:
    """No config supplied -> emit the full canonical schema as-is."""
    return profile.model_dump()
