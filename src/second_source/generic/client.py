"""Scoped HTTP execution of scenario steps against a reference target.

Stdlib-only (urllib) so the installed package stays light. Every request
passes the scope guard first; a run-wide request budget fails closed.
Observations store concrete responses for inference, plus normalized
forms for comparison. Response bodies are size-capped; non-JSON bodies
are recorded as bounded text digests, never executed or trusted.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from typing import Any

from urllib.parse import urlencode, urlsplit

from .normalize import normalize, resolve_bindings, scrub_sensitive
from .scope import GenericScope, ScopeViolation
from .session import ScopeSessionDriver, build_session_driver


class BudgetExceeded(ScopeViolation):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a 3xx must never smuggle the client (and its
    Authorization header) to a host the scope never approved. The 3xx
    response itself is recorded as the observation."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


SAFE_RESPONSE_HEADERS = {
    "content-type", "etag", "cache-control", "retry-after",
    "www-authenticate", "allow", "x-request-id",
}


def _header_items(headers: Any) -> list[tuple[str, str]]:
    if headers is None:
        return []
    try:
        return [(str(k), str(v)) for k, v in headers.items()]
    except Exception:
        return []


def _redacted_headers(items: list[tuple[str, str]]) -> dict[str, Any]:
    """Persistable header evidence: safe values, cookie names only.

    Raw headers (with cookie/token values) are handed to the session
    driver in memory and never returned from the client.
    """
    out: dict[str, Any] = {}
    cookie_names: list[str] = []
    for name, value in items:
        lowered = name.lower()
        if lowered == "set-cookie":
            cookie_name = value.split("=", 1)[0].strip()
            if cookie_name:
                cookie_names.append(cookie_name)
        elif lowered == "location":
            parts = urlsplit(value)
            out["location"] = (
                f"{parts.scheme}://{parts.netloc}{parts.path}"
                if parts.netloc else parts.path)
        elif lowered in SAFE_RESPONSE_HEADERS:
            out[lowered] = value[:200]
    if cookie_names:
        out["set-cookie-names"] = sorted(set(cookie_names))
    return out


def _parse_body(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        text = raw.decode("utf-8", errors="replace")[:500]
        return {"_text": text, "_sha256": hashlib.sha256(raw).hexdigest()[:16]}


class ReferenceClient:
    def __init__(self, scope: GenericScope,
                 session: ScopeSessionDriver | None = None):
        scope.validate_target()
        self.scope = scope
        self.requests_made = 0
        self.session = session or build_session_driver(scope)
        self._drivers: dict[str, ScopeSessionDriver] = {
            "default": self.session}
        for persona in scope.personas:
            self._drivers[persona.name] = build_session_driver(
                scope.for_persona(persona))
        self._ready: set[str] = set()
        # Optional service hook: called on a 401 for an authenticated
        # actor; may block (operator re-auth) or raise to abort.
        self.reauth_handler = None
        self._opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.ProxyHandler({}))

    def set_device_code_handler(self, handler) -> None:
        """Route device-grant user codes to the service (per actor)."""
        for actor_name, driver in self._drivers.items():
            driver.device_code_handler = (
                lambda info, _a=actor_name: handler(_a, info))

    def authenticate(self, actor: str = "default") -> None:
        """Establish one actor's session (scripted login) before probing."""
        if actor in self._ready:
            return
        driver = self._drivers.get(actor)
        if driver is None:
            raise ScopeViolation(f"unknown actor: {actor!r}")

        def _login_request(method: str, path: str, payload: Any = None,
                           form: dict[str, Any] | None = None):
            return self._raw_request(
                method, path, payload,
                {"Accept": "application/json"}, driver=driver, form=form)

        driver.ensure(_login_request)
        self._ready.add(actor)

    def request(self, method: str, path: str, payload: Any = None,
                query: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request_as("default", method, path, payload, query=query)

    def request_as(self, actor: str, method: str, path: str,
                   payload: Any = None,
                   query: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run one request as an actor: ``anonymous`` sends no session
        state and captures none; named actors use their own driver."""
        if actor == "anonymous":
            return self._raw_request(
                method, path, payload,
                {"Accept": "application/json"}, capture_session=False,
                query=query)
        self.authenticate(actor)
        driver = self._drivers[actor]
        headers = driver.apply({"Accept": "application/json"})
        result = self._raw_request(method, path, payload, headers,
                                   driver=driver, query=query)
        if result["status"] == 401 and self.reauth_handler is not None \
                and (driver.scope.login_path or driver.scope.session_ref):
            # Session likely expired. Hand control to the operator,
            # then re-authenticate and retry once: a 401 rejection
            # means the request never executed, so retry is safe.
            self.reauth_handler(actor)
            driver.expire()
            self._ready.discard(actor)
            self.authenticate(actor)
            headers = driver.apply({"Accept": "application/json"})
            result = self._raw_request(method, path, payload, headers,
                                        driver=driver, query=query)
        return result

    def _raw_request(self, method: str, path: str, payload: Any = None,
                     headers: dict[str, str] | None = None,
                     capture_session: bool = True,
                     driver: ScopeSessionDriver | None = None,
                     query: dict[str, Any] | None = None,
                     form: dict[str, Any] | None = None) -> dict[str, Any]:
        method = method.upper()
        self.scope.check(method, path)
        if self.requests_made >= self.scope.max_requests:
            raise BudgetExceeded(
                f"request budget exhausted ({self.scope.max_requests})"
            )
        url = self.scope.base_url + "/" + path.lstrip("/")
        if query:
            url += "?" + urlencode(
                {str(k): str(v) for k, v in query.items() if v is not None})
        data = None
        send_headers = dict(headers or {})
        if form is not None:
            data = urlencode(
                {str(k): str(v) for k, v in form.items()}
            ).encode("utf-8")
            send_headers["Content-Type"] = \
                "application/x-www-form-urlencoded"
        elif payload is not None:
            data = json.dumps(payload).encode("utf-8")
            send_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            url, data=data, headers=send_headers, method=method)
        started = time.perf_counter()
        self.requests_made += 1
        header_items: list[tuple[str, str]] = []
        try:
            with self._opener.open(req, timeout=self.scope.timeout_s) as resp:
                status = resp.status
                header_items = _header_items(resp.info())
                raw = resp.read(self.scope.max_body_bytes + 1)
        except urllib.error.HTTPError as err:
            status = err.code
            header_items = _header_items(err.headers)
            raw = err.read(self.scope.max_body_bytes + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            return {
                "status": 0,
                "body": {"_error": f"{type(err).__name__}"},
                "headers": {},
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "transport_error": True,
            }
        body = _parse_body(raw[: self.scope.max_body_bytes])
        # Raw headers/body go to the in-memory session driver only
        # (token/cookie capture); callers receive redacted metadata.
        if capture_session:
            (driver or self.session).capture(header_items, body)
        return {
            "status": status,
            "body": body,
            "headers": _redacted_headers(header_items),
            "truncated": len(raw) > self.scope.max_body_bytes,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "transport_error": False,
        }

    def reset(self) -> None:
        if self.scope.reset_path:
            result = self.request("POST", self.scope.reset_path, payload={})
            if result.get("transport_error") or not (200 <= result["status"] < 300):
                raise ScopeViolation(
                    "reset hook failed "
                    f"(status {result['status']}); refusing to run against "
                    "un-reset state")

    def run_steps(self, steps: list[dict[str, Any]], *, gate=None,
                  on_observation=None) -> list[dict[str, Any]]:
        """Execute steps in order; `$step.field` bindings use live responses.

        ``gate(step)`` runs before each step and may block (pause /
        approval) or raise to abort the wave. ``on_observation(obs)``
        is notified after each step for live timelines.
        """
        self.reset()
        step_results: dict[str, Any] = {}
        observations: list[dict[str, Any]] = []

        def _record(obs: dict[str, Any]) -> None:
            observations.append(obs)
            if on_observation is not None:
                on_observation(obs)

        for step in steps:
            name = step["name"]
            if gate is not None:
                gate(step)
            try:
                path = resolve_bindings(step["path"], step_results)
                payload = resolve_bindings(step.get("json"), step_results)
                query = resolve_bindings(step.get("query"), step_results)
            except (KeyError, IndexError, TypeError) as err:
                _record({
                    "name": name, "method": step["method"], "path": step["path"],
                    "actor": step.get("actor", "default"),
                    "request": scrub_sensitive(step.get("json")), "status": 0,
                    "body": {"_binding_error": str(err)[:200]},
                    "normalized": None, "binding_failed": True,
                    "intent": step.get("intent", ""),
                })
                step_results[name] = {}
                continue
            result = self.request_as(step.get("actor", "default"),
                                     step["method"], str(path), payload,
                                     query=query if isinstance(query, dict)
                                     else None)
            step_results[name] = result["body"]
            _record({
                "name": name,
                "actor": step.get("actor", "default"),
                "method": step["method"].upper(),
                "path": str(path),
                "path_template": step["path"],
                "query": scrub_sensitive(query) if isinstance(query, dict)
                else None,
                "request": scrub_sensitive(payload),
                "status": result["status"],
                "body": scrub_sensitive(result["body"]),
                "headers": result.get("headers", {}),
                "normalized": normalize(scrub_sensitive(result["body"])),
                "latency_ms": result["latency_ms"],
                "truncated": result.get("truncated", False),
                "transport_error": result["transport_error"],
                "binding_failed": False,
                "intent": step.get("intent", ""),
            })
        return observations
