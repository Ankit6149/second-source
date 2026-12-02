"""Discovery and deterministic probe / held-out scenario generation.

Discovery prefers the target's own OpenAPI document (an authorized,
observable artifact). Probe steps are designed as experiments: each one
distinguishes a behavioral hypothesis (uniqueness, trimming, defaults,
validation status, delete semantics...). Held-out steps use different
values and ordering and are never shown to inference or to any model.
"""
from __future__ import annotations

import copy
import random
import re
from typing import Any

WORDS = (
    "alpha", "bravo", "cedar", "delta", "ember", "fjord", "granite",
    "harbor", "ion", "juniper", "keel", "lumen", "mesa", "north",
    "onyx", "prairie", "quartz", "ridge", "sable", "tundra",
)
MISSING_ID = "00000000-0000-4000-8000-000000000999"


def sample_value(schema: dict[str, Any], rng: random.Random, tag: str) -> Any:
    """Deterministic example value for a JSON-schema-ish fragment."""
    if not isinstance(schema, dict):
        return f"{tag}-{rng.choice(WORDS)}"
    if "example" in schema:
        return schema["example"]
    if "default" in schema and schema.get("type") != "string":
        return schema["default"]
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    kind = schema.get("type", "string")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        return {k: sample_value(v, rng, f"{tag}-{k}") for k, v in props.items()}
    if kind == "array":
        return [sample_value(schema.get("items", {}), rng, tag)]
    if kind == "integer":
        low = int(schema.get("minimum", 1))
        high = int(schema.get("maximum", max(low + 20, 50)))
        return rng.randint(low, high)
    if kind == "number":
        return round(rng.uniform(1, 100), 2)
    if kind == "boolean":
        return True
    word = rng.choice(WORDS)
    return f"{word}-{tag}-{rng.randint(100, 999)}"


def _resolve_ref(doc: dict[str, Any], schema: Any, depth: int = 0) -> Any:
    if depth > 4 or not isinstance(schema, dict):
        return schema
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        node: Any = doc
        for part in ref[2:].split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        return _resolve_ref(doc, node, depth + 1)
    return {k: _resolve_ref(doc, v, depth + 1) for k, v in schema.items()}


def routes_from_openapi(doc: dict[str, Any]) -> list[dict[str, Any]]:
    routes = []
    for path, operations in sorted(doc.get("paths", {}).items()):
        if not isinstance(operations, dict):
            continue
        path_parameters = operations.get("parameters") or []
        for method, operation in operations.items():
            if method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                continue
            request_schema: dict[str, Any] = {}
            body = (operation or {}).get("requestBody", {})
            content = body.get("content", {}) if isinstance(body, dict) else {}
            for media in content.values():
                if isinstance(media, dict) and "schema" in media:
                    request_schema = _resolve_ref(doc, media["schema"]) or {}
                    break
            query_params: list[str] = []
            for param in list(path_parameters) + list(
                    (operation or {}).get("parameters") or []):
                resolved = _resolve_ref(doc, param)
                if isinstance(resolved, dict) \
                        and resolved.get("in") == "query" \
                        and isinstance(resolved.get("name"), str):
                    query_params.append(resolved["name"])
            routes.append({
                "method": method.upper(),
                "path": path,
                "request_schema": request_schema if isinstance(request_schema, dict) else {},
                "query_params": query_params,
            })
    return routes


def is_item_path(path: str) -> bool:
    return bool(re.search(r"\{[^}]+\}$", path.rstrip("/")))


def collection_of(item_path: str) -> str:
    return re.sub(r"/\{[^}]+\}$", "", item_path.rstrip("/")) or "/"


def slug(path: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", path.lower()).strip("_") or "root"


def group_collections(routes: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    """Split routes into CRUD collections and standalone routes."""
    by_path: dict[str, dict[str, dict]] = {}
    for route in routes:
        by_path.setdefault(route["path"], {})[route["method"]] = route
    collections, standalone = [], []
    consumed: set[str] = set()
    for path, methods in sorted(by_path.items()):
        if path in consumed or is_item_path(path):
            continue
        if "POST" in methods and "GET" in methods:
            item = next(
                (p for p in by_path if is_item_path(p) and collection_of(p) == path),
                None,
            )
            entry = {"collection": path, "item": item, "methods": methods,
                     "item_methods": by_path.get(item, {}) if item else {},
                     "list_query_params": methods["GET"].get(
                         "query_params", [])}
            collections.append(entry)
            consumed.add(path)
            if item:
                consumed.add(item)
    for path, methods in by_path.items():
        if path not in consumed:
            standalone.extend(methods.values())
    return collections, standalone


def _sample_body(schema: dict[str, Any], rng: random.Random, tag: str,
                 required_only: bool = False) -> dict[str, Any]:
    body = sample_value(schema, rng, tag)
    if not isinstance(body, dict):
        return {"value": body}
    if required_only:
        required = schema.get("required", [])
        body = {k: v for k, v in body.items() if k in required}
    return body


def _step(name: str, method: str, path: str, intent: str,
          payload: Any = None, query: dict[str, Any] | None = None
          ) -> dict[str, Any]:
    step: dict[str, Any] = {"name": name, "method": method, "path": path,
                            "intent": intent}
    if payload is not None:
        step["json"] = payload
    if query is not None:
        step["query"] = query
    return step


def _pagination_plan(coll: dict[str, Any]) -> dict[str, str] | None:
    """Recognize common pagination parameter shapes for the list route."""
    names = list(coll.get("list_query_params") or [])
    if "limit" in names and "offset" in names:
        return {"style": "limit_offset", "limit_param": "limit",
                "offset_param": "offset"}
    if "page" in names:
        for size_name in ("size", "per_page", "page_size", "limit"):
            if size_name in names:
                return {"style": "page_size", "page_param": "page",
                        "size_param": size_name}
    return None


def _concrete(path: str, bind: str) -> str:
    return re.sub(r"\{[^}]+\}", bind, path)


def collection_probe_steps(coll: dict[str, Any], seed: int) -> list[dict]:
    """Experiment sequence whose answers identify CRUD behavior rules."""
    rng = random.Random(seed)
    path, item = coll["collection"], coll["item"]
    c = slug(path)
    schema = coll["methods"]["POST"].get("request_schema", {})
    required = list(schema.get("required", []))
    props = schema.get("properties", {})
    a = _sample_body(schema, rng, "a")
    b = _sample_body(schema, rng, "b")
    minimal = _sample_body(schema, rng, "m", required_only=True)
    steps = [
        _step(f"{c}_list_initial", "GET", path, "baseline list shape"),
        _step(f"{c}_create_a", "POST", path, "create success status + echo", a),
        _step(f"{c}_create_dup", "POST", path, "exact duplicate behavior", a),
        _step(f"{c}_create_b", "POST", path, "second distinct create", b),
        _step(f"{c}_list_after", "GET", path, "created items visible, order"),
    ]
    if item:
        ref = f"${c}_create_a.$id"
        steps.append(_step(f"{c}_get_a", "GET", _concrete(item, ref),
                           "fetch created item by id"))
        steps.append(_step(f"{c}_get_missing", "GET",
                           _concrete(item, f"${c}_create_a.$missing"),
                           "missing id behavior"))
    pagination = _pagination_plan(coll)
    if pagination and pagination["style"] == "limit_offset":
        steps.append(_step(f"{c}_list_page_limit", "GET", path,
                           "pagination: limit slices the list",
                           query={pagination["limit_param"]: 1}))
        steps.append(_step(f"{c}_list_page_offset", "GET", path,
                           "pagination: offset shifts the window",
                           query={pagination["limit_param"]: 1,
                                  pagination["offset_param"]: 1}))
    elif pagination and pagination["style"] == "page_size":
        steps.append(_step(f"{c}_list_page_1", "GET", path,
                           "pagination: first page",
                           query={pagination["page_param"]: 1,
                                  pagination["size_param"]: 1}))
        steps.append(_step(f"{c}_list_page_2", "GET", path,
                           "pagination: second page differs",
                           query={pagination["page_param"]: 2,
                                  pagination["size_param"]: 1}))
    for field in required[:6]:
        broken = {k: v for k, v in a.items() if k != field}
        steps.append(_step(f"{c}_missing_{slug(field)}", "POST", path,
                           f"required field {field} enforcement", broken))
    str_fields = [k for k, v in props.items()
                  if isinstance(v, dict) and v.get("type", "string") == "string"]
    if str_fields:
        wrong = dict(a)
        wrong[str_fields[0]] = 12345
        steps.append(_step(f"{c}_wrongtype", "POST", path,
                           "type validation", wrong))
        padded = _sample_body(schema, rng, "p")
        if isinstance(padded.get(str_fields[0]), str):
            padded[str_fields[0]] = f"  {padded[str_fields[0]]}  "
            steps.append(_step(f"{c}_create_padded", "POST", path,
                               "whitespace trimming", padded))
        if str_fields[0] in required:
            empty = _sample_body(schema, rng, "e")
            empty[str_fields[0]] = ""
            steps.append(_step(f"{c}_create_empty", "POST", path,
                               "empty string accepted?", empty))
        # Uniqueness attribution: keep one string field identical to A,
        # vary everything else. Rejection implicates that field.
        for field in str_fields[:3]:
            same = _sample_body(schema, rng, f"s-{field}")
            same[field] = a.get(field)
            steps.append(_step(f"{c}_same_{slug(field)}", "POST", path,
                               f"uniqueness of {field}", same))
            if isinstance(a.get(field), str):
                case = dict(same)
                case[field] = str(a[field]).upper()
                steps.append(_step(f"{c}_case_{slug(field)}", "POST", path,
                                   f"case-insensitive uniqueness of {field}",
                                   case))
    int_fields = {k: v for k, v in props.items()
                  if isinstance(v, dict) and v.get("type") == "integer"}
    for field, fschema in list(int_fields.items())[:3]:
        if "minimum" in fschema:
            below = _sample_body(schema, rng, "lo")
            below[field] = int(fschema["minimum"]) - 1
            steps.append(_step(f"{c}_belowmin_{slug(field)}", "POST", path,
                               f"minimum enforcement for {field}", below))
        if "maximum" in fschema:
            above = _sample_body(schema, rng, "hi")
            above[field] = int(fschema["maximum"]) + 1
            steps.append(_step(f"{c}_abovemax_{slug(field)}", "POST", path,
                               f"maximum enforcement for {field}", above))
    steps.append(_step(f"{c}_create_minimal", "POST", path,
                       "server defaults for omitted optionals", minimal))
    if item:
        ref = f"${c}_create_a.$id"
        update_method = next(
            (m for m in ("PUT", "PATCH") if m in coll["item_methods"]), None)
        if update_method:
            upd_schema = coll["item_methods"][update_method].get(
                "request_schema", schema)
            upd = _sample_body(upd_schema, rng, "u")
            steps.append(_step(f"{c}_update_a", update_method,
                               _concrete(item, ref), "update semantics", upd))
            steps.append(_step(f"{c}_get_after_update", "GET",
                               _concrete(item, ref), "update persisted"))
        if "DELETE" in coll["item_methods"]:
            steps.append(_step(f"{c}_delete_a", "DELETE",
                               _concrete(item, ref), "delete success"))
            steps.append(_step(f"{c}_get_after_delete", "GET",
                               _concrete(item, ref), "deleted item is gone"))
            steps.append(_step(f"{c}_delete_again", "DELETE",
                               _concrete(item, ref), "second delete behavior"))
    steps.append(_step(f"{c}_list_final", "GET", path, "final state listing"))
    return steps


def collection_heldout_steps(coll: dict[str, Any], seed: int) -> list[dict]:
    """Fresh values + adversarial ordering; never seen by inference."""
    rng = random.Random(seed)
    path, item = coll["collection"], coll["item"]
    c = slug(path)
    schema = coll["methods"]["POST"].get("request_schema", {})
    props = schema.get("properties", {})
    x = _sample_body(schema, rng, "hx")
    y = _sample_body(schema, rng, "hy")
    steps = [
        _step(f"{c}_h_list0", "GET", path, "heldout baseline"),
        _step(f"{c}_h_create_x", "POST", path, "heldout create", x),
        _step(f"{c}_h_create_y", "POST", path, "heldout create 2", y),
        _step(f"{c}_h_create_dup_x", "POST", path, "heldout duplicate", x),
        _step(f"{c}_h_list", "GET", path, "heldout list"),
    ]
    pagination = _pagination_plan(coll)
    if pagination and pagination["style"] == "limit_offset":
        steps.append(_step(f"{c}_h_list_page", "GET", path,
                           "heldout pagination window",
                           query={pagination["limit_param"]: 1,
                                  pagination["offset_param"]: 1}))
    elif pagination and pagination["style"] == "page_size":
        steps.append(_step(f"{c}_h_list_page", "GET", path,
                           "heldout pagination page",
                           query={pagination["page_param"]: 2,
                                  pagination["size_param"]: 1}))
    str_fields = [k for k, v in props.items()
                  if isinstance(v, dict) and v.get("type", "string") == "string"]
    if str_fields and isinstance(x.get(str_fields[0]), str):
        variant = copy.deepcopy(x)
        variant[str_fields[0]] = str(x[str_fields[0]]).upper()
        steps.append(_step(f"{c}_h_create_case", "POST", path,
                           "case-variant duplicate", variant))
        empty = copy.deepcopy(y)
        empty[str_fields[0]] = ""
        steps.append(_step(f"{c}_h_create_empty", "POST", path,
                           "empty string handling", empty))
    int_fields = [k for k, v in props.items()
                  if isinstance(v, dict) and v.get("type") == "integer"]
    if int_fields:
        edge = _sample_body(schema, rng, "he")
        edge[int_fields[0]] = -1
        steps.append(_step(f"{c}_h_create_negint", "POST", path,
                           "negative integer boundary", edge))
    extra = _sample_body(schema, rng, "hz")
    extra["zz_unknown_field"] = "surprise"
    steps.append(_step(f"{c}_h_create_extra", "POST", path,
                       "unknown field handling", extra))
    if item:
        ref = f"${c}_h_create_x.$id"
        steps.append(_step(f"{c}_h_get_x", "GET", _concrete(item, ref),
                           "heldout fetch"))
        steps.append(_step(f"{c}_h_get_missing", "GET",
                           _concrete(item, f"${c}_h_create_x.$missing"),
                           "heldout missing"))
        if "DELETE" in coll["item_methods"]:
            steps.append(_step(f"{c}_h_delete_missing", "DELETE",
                               _concrete(item, f"${c}_h_create_x.$missing"),
                               "delete nonexistent"))
            steps.append(_step(f"{c}_h_delete_y", "DELETE",
                               _concrete(item, f"${c}_h_create_y.$id"),
                               "heldout delete"))
            steps.append(_step(f"{c}_h_get_deleted_y", "GET",
                               _concrete(item, f"${c}_h_create_y.$id"),
                               "deleted stays gone"))
    steps.append(_step(f"{c}_h_list_final", "GET", path, "heldout final list"))
    return steps


def standalone_steps(route: dict[str, Any], seed: int, prefix: str) -> list[dict]:
    rng = random.Random(seed)
    path = re.sub(r"\{[^}]+\}", "1", route["path"])
    payload = None
    if route["method"] in ("POST", "PUT", "PATCH"):
        payload = _sample_body(route.get("request_schema", {}), rng, prefix)
    return [_step(f"{prefix}_{slug(route['path'])}_{route['method'].lower()}",
                  route["method"], path, "standalone route sample", payload)]


def build_plans(routes: list[dict[str, Any]], seed: int = 7) -> dict[str, list[dict]]:
    collections, standalone = group_collections(routes)
    probe: list[dict] = []
    heldout: list[dict] = []
    for coll in collections:
        probe.extend(collection_probe_steps(coll, seed))
        heldout.extend(collection_heldout_steps(coll, seed + 100003))
    for index, route in enumerate(standalone):
        probe.extend(standalone_steps(route, seed + index, "probe"))
        heldout.extend(standalone_steps(route, seed + 50021 + index, "held"))
    return {"probe": probe, "heldout": heldout,
            "collections": collections, "standalone": standalone}

