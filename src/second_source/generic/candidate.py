"""Candidate runtime: executes an inferred BehavioralSpec in-process.

The section between the EMBED markers is pure stdlib and is copied
verbatim into emitted standalone projects, so the verified semantics
and the shipped app can never drift apart.
"""
from __future__ import annotations

# --- EMBED START ---
import copy as _copy
import re as _re
import uuid as _uuid
from datetime import datetime as _dt, timezone as _tz


def _now_iso() -> str:
    return _dt.now(_tz.utc).isoformat().replace("+00:00", "Z")


def _fill(template, current_id=None):
    """Instantiate a recorded body template with fresh volatile values."""
    if isinstance(template, dict):
        return {k: _fill(v, current_id) for k, v in template.items()}
    if isinstance(template, list):
        return [_fill(v, current_id) for v in template]
    if template == "<id>":
        return current_id if current_id is not None else 1
    if template == "<uuid>":
        return str(_uuid.uuid4())
    if template == "<timestamp>":
        return _now_iso()
    return template


def _type_ok(value, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return True


class CandidateApp:
    """In-memory interpreter for a Second Source BehavioralSpec."""

    def __init__(self, spec: dict):
        self.spec = spec
        self.reset()

    def reset(self) -> None:
        self._store: dict[str, list[dict]] = {
            path: [] for path in self.spec.get("collections", {})
        }
        self._counters: dict[str, int] = {
            path: 0 for path in self.spec.get("collections", {})
        }
        self._owners: dict[str, dict[str, str]] = {
            path: {} for path in self.spec.get("collections", {})
        }

    # -- routing ------------------------------------------------------
    def handle(self, method: str, path: str, payload=None,
               authenticated: bool = True, actor: str = "default",
               query: dict | None = None):
        method = method.upper()
        path = "/" + path.strip().strip("/")
        for coll_path, coll in self.spec.get("collections", {}).items():
            if path == coll_path:
                if coll.get("auth", {}).get("requires_auth") \
                        and not authenticated:
                    return self._error(coll, "unauthorized")
                if method == "GET":
                    return self._list(coll_path, coll, actor, query or {})
                if method == "POST":
                    return self._create(coll_path, coll, payload or {}, actor)
            item_path = coll.get("item_path")
            if item_path:
                pattern = "^" + _re.sub(
                    r"\{[^}]+\}", r"([^/]+)",
                    _re.escape(item_path).replace(
                        r"\{", "{").replace(r"\}", "}")) + "$"
                match = _re.match(pattern, path)
                if match:
                    if coll.get("auth", {}).get("requires_auth") \
                            and not authenticated:
                        return self._error(coll, "unauthorized")
                    ident = match.group(1)
                    if method == "GET":
                        return self._get(coll_path, coll, ident, actor)
                    if method in ("PUT", "PATCH"):
                        return self._update(coll_path, coll, ident,
                                            payload or {}, method, actor)
                    if method == "DELETE":
                        return self._delete(coll_path, coll, ident, actor)
        for route in self.spec.get("standalone", []):
            pattern = "^" + _re.sub(
                r"\{[^}]+\}", r"[^/]+",
                _re.escape(route["path"]).replace(
                    r"\{", "{").replace(r"\}", "}")) + "$"
            if route["method"] == method and _re.match(pattern, path):
                return route["status"], _fill(route.get("body_template"))
        return 404, {"detail": "route not in reconstructed spec"}

    # -- helpers ------------------------------------------------------
    def _error(self, coll: dict, kind: str, current_id=None):
        status = coll["statuses"].get(kind, 400)
        template = coll.get("error_templates", {}).get(kind)
        body = _fill(template, current_id) if template is not None else {
            "detail": kind}
        return status, body

    def _project(self, coll: dict, item: dict) -> dict:
        fields = coll.get("response_fields")
        if not fields:
            return _copy.deepcopy(item)
        return {k: _copy.deepcopy(item[k]) for k in fields if k in item}

    def _find(self, coll_path: str, coll: dict, ident: str):
        id_field = coll["id_field"]
        for item in self._store[coll_path]:
            if str(item.get(id_field)) == str(ident):
                return item
        return None

    def _isolated(self, coll: dict) -> bool:
        return coll.get("auth", {}).get("isolation") == "per_user"

    def _visible(self, coll_path: str, coll: dict, item: dict,
                 actor: str) -> bool:
        if not self._isolated(coll):
            return True
        return self._owners.get(coll_path, {}).get(
            str(item.get(coll["id_field"]))) == actor

    def _denied(self, coll: dict, missing_kind: str, ident: str):
        if coll.get("auth", {}).get("isolation_denied_status") == 403:
            return self._error(coll, "forbidden", ident)
        return self._error(coll, missing_kind, ident)

    def _validate(self, coll: dict, payload: dict, *, partial: bool):
        """Return (cleaned, error_kind). error_kind None means valid."""
        if not isinstance(payload, dict):
            return None, "validation"
        fields = coll["fields"]
        if not coll.get("allow_unknown_fields", True):
            if any(k not in fields for k in payload):
                return None, "validation"
        cleaned: dict = {}
        for name, rule in fields.items():
            if name not in payload:
                if rule.get("required") and not partial:
                    return None, "validation"
                if not partial and "default" in rule:
                    cleaned[name] = _copy.deepcopy(rule["default"])
                continue
            value = payload[name]
            if not _type_ok(value, rule.get("type", "any")):
                return None, "validation"
            if isinstance(value, str):
                if rule.get("trim"):
                    value = value.strip()
                if rule.get("nonempty") and value == "":
                    if "empty" in coll.get("statuses", {}) or \
                            "empty" in coll.get("error_templates", {}):
                        return None, "empty"
                    return None, "validation"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                if "minimum" in rule and value < rule["minimum"]:
                    return None, "validation"
                if "maximum" in rule and value > rule["maximum"]:
                    return None, "validation"
            cleaned[name] = value
        return cleaned, None

    def _check_unique(self, coll_path: str, coll: dict, cleaned: dict,
                      exclude: dict | None = None,
                      actor: str = "default") -> bool:
        for name, rule in coll["fields"].items():
            if not rule.get("unique") or name not in cleaned:
                continue
            mine = cleaned[name]
            for other in self._store[coll_path]:
                if other is exclude or name not in other:
                    continue
                if self._isolated(coll) and not self._visible(
                        coll_path, coll, other, actor):
                    continue
                theirs = other[name]
                if (rule.get("unique_case_insensitive")
                        and isinstance(mine, str) and isinstance(theirs, str)):
                    if mine.casefold() == theirs.casefold():
                        return False
                elif mine == theirs:
                    return False
        return True

    # -- operations ---------------------------------------------------
    @staticmethod
    def _paginate(coll: dict, items: list, query: dict) -> list:
        pagination = coll.get("pagination") or {}
        style = pagination.get("style")

        def _int(name, default):
            try:
                return int(query.get(name, default))
            except (TypeError, ValueError):
                return default

        if style == "limit_offset":
            offset = max(_int(pagination.get("offset_param", "offset"), 0), 0)
            limit_raw = query.get(pagination.get("limit_param", "limit"))
            if limit_raw is None:
                return items[offset:]
            return items[offset:offset + max(_int(
                pagination.get("limit_param", "limit"), 0), 0)]
        if style == "page_size":
            page = max(_int(pagination.get("page_param", "page"), 1), 1)
            size_raw = query.get(pagination.get("size_param", "size"))
            if size_raw is None:
                return items
            size = max(_int(pagination.get("size_param", "size"), 0), 0)
            start = (page - 1) * size
            return items[start:start + size]
        return items

    def _list(self, coll_path: str, coll: dict, actor: str = "default",
              query: dict | None = None):
        visible = [it for it in self._store[coll_path]
                   if self._visible(coll_path, coll, it, actor)]
        total = len(visible)
        page = self._paginate(coll, visible, query or {})
        items = [self._project(coll, it) for it in page]
        wrapper = coll.get("list_wrapper")
        if wrapper:
            body = {wrapper: items}
            for key, kind in coll.get("list_meta", {}).items():
                if kind == "count":
                    body[key] = total
        else:
            body = items
        return coll["statuses"].get("list", 200), body

    def _create(self, coll_path: str, coll: dict, payload: dict,
                actor: str = "default"):
        cleaned, err = self._validate(coll, payload, partial=False)
        if err:
            return self._error(coll, err)
        if not self._check_unique(coll_path, coll, cleaned, actor=actor):
            return self._error(coll, "conflict")
        item = dict(cleaned)
        id_field = coll["id_field"]
        if coll.get("id_kind") == "uuid":
            item[id_field] = str(_uuid.uuid4())
        else:
            self._counters[coll_path] += 1
            item[id_field] = self._counters[coll_path]
        for server_field in coll.get("server_fields", []):
            if server_field != id_field and server_field not in item:
                item[server_field] = _now_iso()
        self._store[coll_path].append(item)
        if self._isolated(coll):
            self._owners[coll_path][str(item[id_field])] = actor
        return coll["statuses"].get("create", 201), self._project(coll, item)

    def _get(self, coll_path: str, coll: dict, ident: str,
             actor: str = "default"):
        item = self._find(coll_path, coll, ident)
        if item is None:
            return self._error(coll, "not_found", ident)
        if not self._visible(coll_path, coll, item, actor):
            return self._denied(coll, "not_found", ident)
        return coll["statuses"].get("get", 200), self._project(coll, item)

    def _update(self, coll_path: str, coll: dict, ident: str,
                payload: dict, method: str, actor: str = "default"):
        item = self._find(coll_path, coll, ident)
        if item is None:
            return self._error(coll, "not_found", ident)
        if not self._visible(coll_path, coll, item, actor):
            return self._denied(coll, "not_found", ident)
        partial = method == "PATCH"
        cleaned, err = self._validate(coll, payload, partial=partial)
        if err:
            return self._error(coll, err)
        if not self._check_unique(coll_path, coll, cleaned,
                                   exclude=item, actor=actor):
            return self._error(coll, "conflict")
        if partial:
            item.update(cleaned)
        else:
            keep = {k: item[k] for k in coll.get("server_fields", [])
                    if k in item}
            keep[coll["id_field"]] = item[coll["id_field"]]
            item.clear()
            item.update({**cleaned, **keep})
        return coll["statuses"].get("update", 200), self._project(coll, item)

    def _delete(self, coll_path: str, coll: dict, ident: str,
                actor: str = "default"):
        item = self._find(coll_path, coll, ident)
        if item is None:
            return self._error(coll, "delete_missing", ident)
        if not self._visible(coll_path, coll, item, actor):
            return self._denied(coll, "delete_missing", ident)
        self._store[coll_path].remove(item)
        self._owners.get(coll_path, {}).pop(str(ident), None)
        status = coll["statuses"].get("delete", 204)
        if status == 204:
            return status, None
        if coll.get("delete_wrapper"):
            return status, {coll["delete_wrapper"]: self._project(coll, item)}
        body = self._project(coll, item) if coll.get("delete_returns_item") else {}
        return status, body

# --- EMBED END ---


def run_candidate_steps(spec: dict, steps: list[dict]) -> list[dict]:
    """Execute scenario steps against a fresh CandidateApp (verifier side)."""
    from .normalize import normalize, resolve_bindings, scrub_sensitive

    app = CandidateApp(spec)
    step_results: dict = {}
    results: list[dict] = []
    for step in steps:
        name = step["name"]
        try:
            path = resolve_bindings(step["path"], step_results)
            payload = resolve_bindings(step.get("json"), step_results)
            query = resolve_bindings(step.get("query"), step_results)
        except (KeyError, IndexError, TypeError) as err:
            results.append({"name": name, "method": step["method"],
                            "path": step["path"], "status": 0,
                            "body": {"_binding_error": str(err)[:200]},
                            "normalized": None, "binding_failed": True})
            step_results[name] = {}
            continue
        status, body = app.handle(
            step["method"], str(path), payload,
            authenticated=step.get("actor", "default") != "anonymous",
            actor=step.get("actor", "default"),
            query=query if isinstance(query, dict) else None)
        step_results[name] = body
        results.append({"name": name, "method": step["method"].upper(),
                        "path": str(path), "path_template": step["path"],
                        "request": scrub_sensitive(payload), "status": status,
                        "body": scrub_sensitive(body),
                        "normalized": normalize(scrub_sensitive(body)),
                        "binding_failed": False,
                        "intent": step.get("intent", "")})
    return results

