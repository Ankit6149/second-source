"""Evidence compiler: probe observations -> BehavioralSpec.

Every rule in the spec cites the observation(s) that proved it, and
anything the probes could not settle is recorded under `unknowns`
instead of being guessed silently. OpenAPI declarations are treated
as hypotheses: observed behavior wins on conflict.
"""
from __future__ import annotations

from typing import Any

from .normalize import UUID_RE, is_volatile_value
from .plan import slug


def _by_name(observations: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {obs["name"]: obs for obs in observations}


def _ok(obs: dict[str, Any] | None) -> bool:
    return bool(obs) and 200 <= int(obs.get("status", 0)) < 300


def _rejected(obs: dict[str, Any] | None) -> bool:
    return bool(obs) and int(obs.get("status", 0)) >= 400


def _find_id_field(body: Any) -> tuple[str, str] | None:
    if isinstance(body, dict):
        for key, value in body.items():
            if is_volatile_value(key, value) == "id" or (
                isinstance(value, str) and UUID_RE.match(value)
            ):
                kind = "uuid" if isinstance(value, str) and UUID_RE.match(value) else (
                    "int" if isinstance(value, int) else "str")
                return key, kind
    return None


def _infer_collection(coll: dict[str, Any], obs: dict[str, dict],
                      hypotheses: list[str], unknowns: list[str]) -> dict:
    path = coll["collection"]
    c = slug(path)
    schema = coll["methods"]["POST"].get("request_schema", {})
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    declared_required = list(schema.get("required", []))
    create_a = obs.get(f"{c}_create_a")
    fields: dict[str, dict[str, Any]] = {}
    for name, fschema in props.items():
        rule: dict[str, Any] = {"type": fschema.get("type", "string"),
                                "required": name in declared_required}
        if "default" in fschema:
            rule["default"] = fschema["default"]
        fields[name] = rule
    if not fields and create_a and isinstance(create_a.get("request"), dict):
        for name, value in create_a["request"].items():
            kind = ("integer" if isinstance(value, int)
                    else "number" if isinstance(value, float)
                    else "boolean" if isinstance(value, bool) else "string")
            fields[name] = {"type": kind, "required": True}
        unknowns.append(
            f"{path}: no request schema discovered; field types guessed "
            "from one create sample")

    statuses: dict[str, int] = {"list": 200, "get": 200, "create": 201,
                                "update": 200, "delete": 204,
                                "not_found": 404, "delete_missing": 404,
                                "validation": 422, "conflict": 409,
                                "unauthorized": 401, "forbidden": 403}
    error_templates: dict[str, Any] = {}
    spec: dict[str, Any] = {
        "item_path": coll["item"], "id_field": "id", "id_kind": "int",
        "fields": fields, "server_fields": ["id"],
        "response_fields": None, "list_wrapper": None,
        "statuses": statuses, "error_templates": error_templates,
        "auth": {"requires_auth": False, "anonymous_status": None,
                 "isolation": "unknown", "isolation_denied_status": None},
        "pagination": {"style": "unknown"},
        "allow_unknown_fields": schema.get("additionalProperties") is not False,
        "delete_returns_item": False,
    }
    if not _ok(create_a):
        unknowns.append(
            f"{path}: baseline create did not succeed (status "
            f"{create_a.get('status') if create_a else 'no observation'}); "
            "collection behavior is largely unknown")
        return spec

    body_a = create_a["body"] if isinstance(create_a.get("body"), dict) else {}
    statuses["create"] = int(create_a["status"])
    found = _find_id_field(body_a)
    if found:
        spec["id_field"], spec["id_kind"] = found
    request_a = create_a.get("request") or {}
    spec["server_fields"] = [k for k in body_a if k not in request_a] or [
        spec["id_field"]]
    spec["response_fields"] = list(body_a.keys()) or None
    hypotheses.append(
        f"{path}: create returns {statuses['create']} with server fields "
        f"{spec['server_fields']} (evidence: {c}_create_a)")

    # Required-field enforcement + validation status.
    for name in list(fields):
        miss = obs.get(f"{c}_missing_{slug(name)}")
        if miss is None:
            continue
        if _rejected(miss):
            fields[name]["required"] = True
            statuses["validation"] = int(miss["status"])
            error_templates.setdefault("validation", miss.get("normalized"))
            hypotheses.append(f"{path}.{name} is required "
                              f"(evidence: missing probe -> {miss['status']})")
        elif _ok(miss) and fields[name].get("required"):
            fields[name]["required"] = False
            hypotheses.append(f"{path}.{name} declared required but omission "
                              "was accepted; evidence wins")
    wrong = obs.get(f"{c}_wrongtype")
    if _rejected(wrong):
        statuses.setdefault("validation", int(wrong["status"]))
        statuses["validation"] = int(wrong["status"])
        error_templates.setdefault("validation", wrong.get("normalized"))
    elif _ok(wrong):
        unknowns.append(f"{path}: wrong-type value was accepted/coerced; "
                        "strict type checks may diverge")

    # Defaults from minimal create.
    minimal = obs.get(f"{c}_create_minimal")
    if _ok(minimal) and isinstance(minimal.get("body"), dict):
        sent = minimal.get("request") or {}
        for name, value in minimal["body"].items():
            if name in fields and name not in sent and name not in spec["server_fields"]:
                fields[name]["default"] = value
                hypotheses.append(f"{path}.{name} defaults to {value!r} "
                                  "(evidence: minimal create)")
    # Trim + empty-string rules.
    padded = obs.get(f"{c}_create_padded")
    if _ok(padded) and isinstance(padded.get("body"), dict):
        for name, sent_value in (padded.get("request") or {}).items():
            got = padded["body"].get(name)
            if isinstance(sent_value, str) and got == sent_value.strip() != sent_value:
                fields[name]["trim"] = True
                hypotheses.append(f"{path}.{name} is whitespace-trimmed "
                                  "(evidence: padded create)")
    empty = obs.get(f"{c}_create_empty")
    if _rejected(empty):
        for name, value in (empty.get("request") or {}).items():
            if value == "" and name in fields:
                fields[name]["nonempty"] = True
                hypotheses.append(f"{path}.{name} rejects empty string")
        # Empty-string rejection is its own error class: targets often
        # answer it with a different body than missing-field validation.
        statuses.setdefault("empty", int(empty["status"]))
        error_templates.setdefault("empty", empty.get("normalized"))
    return _infer_collection_rest(coll, obs, spec, hypotheses, unknowns)


def _infer_collection_rest(coll, obs, spec, hypotheses, unknowns):
    path, c = coll["collection"], slug(coll["collection"])
    fields, statuses = spec["fields"], spec["statuses"]
    error_templates = spec["error_templates"]
    schema = coll["methods"]["POST"].get("request_schema", {})
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}

    # Uniqueness attribution.
    dup = obs.get(f"{c}_create_dup")
    attributed = False
    for name in fields:
        same = obs.get(f"{c}_same_{slug(name)}")
        if _rejected(same):
            fields[name]["unique"] = True
            statuses["conflict"] = int(same["status"])
            error_templates.setdefault("conflict", same.get("normalized"))
            attributed = True
            hypotheses.append(f"{path}.{name} is unique "
                              f"(evidence: same-value probe -> {same['status']})")
            case = obs.get(f"{c}_case_{slug(name)}")
            if _rejected(case):
                fields[name]["unique_case_insensitive"] = True
                hypotheses.append(
                    f"{path}.{name} uniqueness is case-insensitive")
    if _rejected(dup) and not attributed:
        statuses["conflict"] = int(dup["status"])
        error_templates.setdefault("conflict", dup.get("normalized"))
        unknowns.append(f"{path}: exact duplicates are rejected but no single "
                        "field could be attributed (possible composite rule)")
    # Numeric bounds: schema claim kept only when enforcement observed.
    for name, fschema in props.items():
        if not isinstance(fschema, dict) or name not in fields:
            continue
        below = obs.get(f"{c}_belowmin_{slug(name)}")
        if "minimum" in fschema and _rejected(below):
            fields[name]["minimum"] = fschema["minimum"]
            hypotheses.append(f"{path}.{name} enforces minimum "
                              f"{fschema['minimum']}")
        above = obs.get(f"{c}_abovemax_{slug(name)}")
        if "maximum" in fschema and _rejected(above):
            fields[name]["maximum"] = fschema["maximum"]
            hypotheses.append(f"{path}.{name} enforces maximum "
                              f"{fschema['maximum']}")
    # List / item / delete semantics.
    initial = obs.get(f"{c}_list_initial")
    if initial and int(initial.get("status", 0)):
        statuses["list"] = int(initial["status"])
    after = obs.get(f"{c}_list_after")
    if after and isinstance(after.get("body"), dict):
        for key, value in after["body"].items():
            if isinstance(value, list):
                spec["list_wrapper"] = key
                break
        wrapper = spec.get("list_wrapper")
        if wrapper:
            meta: dict[str, str] = {}
            for key, value in after["body"].items():
                if key != wrapper and isinstance(value, int) \
                        and value == len(after["body"][wrapper]):
                    initial_body = (initial or {}).get("body") or {}
                    if not isinstance(initial_body, dict) or \
                            initial_body.get(key) == len(
                                initial_body.get(wrapper, [])):
                        meta[key] = "count"
                        hypotheses.append(
                            f"{path}: list field {key!r} mirrors the item "
                            "count (evidence: list observations)")
            if meta:
                spec["list_meta"] = meta
    get_a = obs.get(f"{c}_get_a")
    if get_a and int(get_a.get("status", 0)):
        statuses["get"] = int(get_a["status"])
    missing = obs.get(f"{c}_get_missing")
    if missing and int(missing.get("status", 0)):
        statuses["not_found"] = int(missing["status"])
        error_templates.setdefault("not_found", missing.get("normalized"))
    upd = obs.get(f"{c}_update_a")
    if upd and int(upd.get("status", 0)):
        statuses["update"] = int(upd["status"])
    delete = obs.get(f"{c}_delete_a")
    if delete and int(delete.get("status", 0)):
        statuses["delete"] = int(delete["status"])
        body = delete.get("body")
        spec["delete_returns_item"] = bool(
            isinstance(body, dict) and spec["id_field"] in body)
        if isinstance(body, dict) and not spec["delete_returns_item"]:
            for key, value in body.items():
                if isinstance(value, dict) and spec["id_field"] in value:
                    spec["delete_wrapper"] = key
                    hypotheses.append(
                        f"{path}: delete returns the removed item under "
                        f"{key!r} (evidence: delete probe)")
                    break
    again = obs.get(f"{c}_delete_again")
    if again and int(again.get("status", 0)):
        statuses["delete_missing"] = int(again["status"])
        error_templates.setdefault("delete_missing", again.get("normalized"))
        error_templates.setdefault("not_found", again.get("normalized"))
    anon_obs = [obs.get(f"{c}_anon_list"), obs.get(f"{c}_anon_create")]
    anon_seen = [o for o in anon_obs if o and int(o.get("status", 0))]
    auth_settled = False
    for anon in anon_seen:
        anon_status = int(anon["status"])
        if anon_status in (401, 403):
            spec["auth"] = {"requires_auth": True,
                            "anonymous_status": anon_status}
            statuses["unauthorized"] = anon_status
            error_templates.setdefault("unauthorized", anon.get("normalized"))
            hypotheses.append(
                f"{path}: anonymous access is rejected with {anon_status} "
                "(evidence: anonymous boundary probe)")
            auth_settled = True
            break
    if not auth_settled and any(_ok(o) for o in anon_seen):
        ok_status = next(int(o["status"]) for o in anon_seen if _ok(o))
        spec["auth"] = {"requires_auth": False,
                        "anonymous_status": ok_status}
        hypotheses.append(
            f"{path}: anonymous access succeeds (evidence: anonymous "
            "boundary probe)")
        auth_settled = True
    iso_mine = obs.get(f"{c}_iso_create_mine")
    iso_cross = obs.get(f"{c}_iso_get_other")
    isolation_settled = False
    if _ok(iso_mine) and iso_cross and int(iso_cross.get("status", 0)):
        cross_status = int(iso_cross["status"])
        if cross_status in (403, 404):
            spec["auth"]["isolation"] = "per_user"
            spec["auth"]["isolation_denied_status"] = cross_status
            if cross_status == 403:
                error_templates.setdefault(
                    "forbidden", iso_cross.get("normalized"))
            hypotheses.append(
                f"{path}: per-user data isolation — another signed-in "
                f"user is denied access with {cross_status} "
                "(evidence: persona isolation probe)")
            isolation_settled = True
        elif _ok(iso_cross):
            spec["auth"]["isolation"] = "shared"
            hypotheses.append(
                f"{path}: data is shared across signed-in users "
                "(evidence: persona isolation probe)")
            isolation_settled = True
    def _obs_items(o: Any) -> list[dict]:
        if not o:
            return []
        body = o.get("body")
        if isinstance(body, list):
            return [i for i in body if isinstance(i, dict)]
        if isinstance(body, dict) and spec.get("list_wrapper"):
            value = body.get(spec["list_wrapper"])
            if isinstance(value, list):
                return [i for i in value if isinstance(i, dict)]
        return []

    pagination_settled = False
    _idf = spec["id_field"]
    _lim = obs.get(f"{c}_list_page_limit")
    _off = obs.get(f"{c}_list_page_offset")
    if _ok(_lim) and _ok(_off):
        _li, _oi = _obs_items(_lim), _obs_items(_off)
        _q1 = _lim.get("query") or {}
        _q2 = _off.get("query") or {}
        _limit_param = next(iter(_q1), "limit")
        _offset_param = next((k for k in _q2 if k != _limit_param), "offset")
        if len(_li) == 1 and len(_oi) == 1 \
                and _li[0].get(_idf) != _oi[0].get(_idf):
            spec["pagination"] = {"style": "limit_offset",
                                  "limit_param": _limit_param,
                                  "offset_param": _offset_param}
            hypotheses.append(
                f"{path}: limit/offset pagination via "
                f"{_limit_param!r}/{_offset_param!r} "
                "(evidence: pagination probes)")
            pagination_settled = True
    if not pagination_settled:
        _p1 = obs.get(f"{c}_list_page_1")
        _p2 = obs.get(f"{c}_list_page_2")
        if _ok(_p1) and _ok(_p2):
            _i1, _i2 = _obs_items(_p1), _obs_items(_p2)
            _q1 = _p1.get("query") or {}
            _q2 = _p2.get("query") or {}
            _page_param = next(
                (k for k in _q1 if _q1.get(k) != _q2.get(k)), None)
            _size_param = next(
                (k for k in _q1 if k != _page_param), None)
            if len(_i1) == 1 and len(_i2) == 1 \
                    and _i1[0].get(_idf) != _i2[0].get(_idf) \
                    and _page_param and _size_param:
                spec["pagination"] = {"style": "page_size",
                                      "page_param": _page_param,
                                      "size_param": _size_param}
                hypotheses.append(
                    f"{path}: page/size pagination via "
                    f"{_page_param!r}/{_size_param!r} "
                    "(evidence: pagination probes)")
                pagination_settled = True
    unsettled = ["unknown-field handling"]
    if auth_settled:
        unsettled.append("credential validation/roles"
                         if isolation_settled else
                         "credential validation/roles/per-user isolation")
    else:
        unsettled.append("auth")
    if not pagination_settled:
        unsettled.append("pagination")
    unsettled.append("concurrency")
    unknowns.append(f"{path}: {', '.join(unsettled)} were not settled "
                    "by the probe wave")
    return spec


def infer_spec(*, target_name: str, base_url: str,
               collections: list[dict[str, Any]],
               standalone: list[dict[str, Any]],
               observations: list[dict[str, Any]]) -> dict[str, Any]:
    obs = _by_name(observations)
    hypotheses: list[str] = []
    unknowns: list[str] = []
    spec: dict[str, Any] = {
        "version": 1,
        "kind": "second-source/behavioral-spec",
        "generated_by": "second-source generic compiler (NON_AI)",
        "target": {"name": target_name, "base_url": base_url},
        "collections": {},
        "standalone": [],
        "hypotheses": hypotheses,
        "unknowns": unknowns,
    }
    for coll in collections:
        spec["collections"][coll["collection"]] = _infer_collection(
            coll, obs, hypotheses, unknowns)
    for route in standalone:
        name = f"probe_{slug(route['path'])}_{route['method'].lower()}"
        hit = obs.get(name)
        if hit:
            spec["standalone"].append({
                "method": route["method"], "path": route["path"],
                "status": int(hit.get("status", 200)),
                "body_template": hit.get("normalized"),
            })
            unknowns.append(
                f"{route['method']} {route['path']}: standalone route is "
                "replayed from one observation (low confidence)")
    return spec

