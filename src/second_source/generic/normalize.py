"""Response shapes, volatile-value binding, and normalized comparison.

Two different servers never produce the same ids or timestamps, so raw
equality is meaningless. Instead:
- `shape_of` describes structure (types, fields, formats).
- Scenario steps reference earlier responses with `$step.field` bindings,
  resolved per-side with that side's own concrete values.
- `normalize` replaces volatile values (ids, UUIDs, timestamps) with
  typed placeholders so reference and candidate outputs can be compared
  on behavior, not on generated values.
"""
from __future__ import annotations

import re
from typing import Any

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
ISO_TS_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)
BIND_RE = re.compile(r"\$([A-Za-z_][\w-]*)\.([\w.$\[\]]+)")

VOLATILE_NAMES = {
    "id", "created_at", "createdat", "updated_at", "updatedat",
    "created", "modified_at", "timestamp", "ts",
}


def is_volatile_value(field: str | None, value: Any) -> str | None:
    """Return a volatile kind ('id'/'timestamp'/'uuid') or None."""
    if isinstance(value, str):
        if UUID_RE.match(value):
            return "uuid"
        if ISO_TS_RE.match(value):
            return "timestamp"
    if field is not None:
        lowered = field.lower()
        if lowered in VOLATILE_NAMES or lowered.endswith("_id"):
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                return "id" if "id" in lowered else "timestamp"
    return None


def shape_of(value: Any, depth: int = 0) -> dict[str, Any]:
    if depth > 8:
        return {"type": "any"}
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        shape: dict[str, Any] = {"type": "string"}
        if UUID_RE.match(value):
            shape["format"] = "uuid"
        elif ISO_TS_RE.match(value):
            shape["format"] = "date-time"
        return shape
    if isinstance(value, list):
        item = shape_of(value[0], depth + 1) if value else {"type": "any"}
        return {"type": "array", "items": item}
    if isinstance(value, dict):
        return {
            "type": "object",
            "fields": {k: shape_of(v, depth + 1) for k, v in value.items()},
        }
    return {"type": "any"}


def merge_shapes(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    if a == b:
        return a
    if a.get("type") != b.get("type"):
        return {"type": "any"}
    if a.get("type") == "object":
        fields = {}
        for key in sorted(set(a["fields"]) | set(b["fields"])):
            if key in a["fields"] and key in b["fields"]:
                fields[key] = merge_shapes(a["fields"][key], b["fields"][key])
            else:
                fields[key] = a["fields"].get(key) or b["fields"].get(key)
        return {"type": "object", "fields": fields}
    if a.get("type") == "array":
        return {"type": "array", "items": merge_shapes(a["items"], b["items"])}
    return a


def normalize(value: Any, field: str | None = None, depth: int = 0) -> Any:
    """Replace volatile leaves with typed placeholders, recursively."""
    if depth > 10:
        return "<deep>"
    kind = is_volatile_value(field, value)
    if kind:
        return f"<{kind}>"
    if isinstance(value, dict):
        return {k: normalize(v, k, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, field, depth + 1) for v in value]
    return value


def missing_variant(payload: Any) -> Any:
    """A well-typed but nonexistent id, derived from a created resource."""
    ident = find_id(payload)
    if isinstance(ident, int):
        return 999999999
    if isinstance(ident, str) and UUID_RE.match(ident):
        return "00000000-0000-4000-8000-000000000999"
    return f"missing-{ident}"


def find_id(payload: Any) -> Any:
    """Best-effort primary-id value of a created resource body."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            if is_volatile_value(key, value) == "id" or (
                isinstance(value, str) and UUID_RE.match(value)
            ):
                return value
    raise KeyError("no id-like field in payload")


def _dig(payload: Any, dotted: str) -> Any:
    current = payload
    for part in dotted.split("."):
        if part == "$id":
            current = find_id(current)
            continue
        if part == "$missing":
            current = missing_variant(current)
            continue
        if part.endswith("]") and "[" in part:
            key, _, index = part.partition("[")
            if key:
                current = current[key]
            current = current[int(index[:-1])]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(f"cannot resolve .{part} in binding")
    return current


def resolve_bindings(value: Any, step_results: dict[str, Any]) -> Any:
    """Substitute `$step.field` (whole-string or embedded) from prior steps."""
    if isinstance(value, str):
        whole = BIND_RE.fullmatch(value)
        if whole:
            return _dig(step_results[whole.group(1)], whole.group(2))

        def _sub(match: re.Match[str]) -> str:
            return str(_dig(step_results[match.group(1)], match.group(2)))

        return BIND_RE.sub(_sub, value)
    if isinstance(value, dict):
        return {k: resolve_bindings(v, step_results) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_bindings(v, step_results) for v in value]
    return value


def bodies_equal(reference: Any, candidate: Any) -> bool:
    return normalize(reference) == normalize(candidate)


SENSITIVE_KEY_RE = re.compile(
    r"(^|[-_])(api[-_]?key|access[-_]?key|token|secret|pwd|passwd|password|"
    r"session|cookie|credentials?|authorization|bearer|private[-_]?key|"
    r"client[-_]?secret)([-_]|$)|^(auth|jwt)$", re.IGNORECASE)
SENSITIVE_VALUE_RE = re.compile(
    r"^(Bearer|Basic)\s+\S+$|^[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."
    r"[A-Za-z0-9_-]{5,}$")


def scrub_sensitive(value: Any, depth: int = 0) -> Any:
    """Redact credential-shaped values before evidence is stored or sent
    to a model. Keys like `api_key`/`token`/`password` could be echoed by
    a target; their values are secrets, not behavior."""
    if depth > 10:
        return "<deep>"
    if isinstance(value, dict):
        return {
            k: ("<redacted>" if SENSITIVE_KEY_RE.search(str(k))
                else scrub_sensitive(v, depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [scrub_sensitive(v, depth + 1) for v in value]
    if isinstance(value, str) and SENSITIVE_VALUE_RE.match(value.strip()):
        return "<redacted>"
    return value
