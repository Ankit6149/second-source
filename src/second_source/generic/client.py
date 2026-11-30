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

from .normalize import normalize, resolve_bindings, scrub_sensitive
from .scope import GenericScope, ScopeViolation


class BudgetExceeded(ScopeViolation):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: a 3xx must never smuggle the client (and its
    Authorization header) to a host the scope never approved. The 3xx
    response itself is recorded as the observation."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802
        return None


def _parse_body(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        text = raw.decode("utf-8", errors="replace")[:500]
        return {"_text": text, "_sha256": hashlib.sha256(raw).hexdigest()[:16]}


class ReferenceClient:
    def __init__(self, scope: GenericScope):
        scope.validate_target()
        self.scope = scope
        self.requests_made = 0
        self._auth = scope.auth_headers()
        self._opener = urllib.request.build_opener(
            _NoRedirect(), urllib.request.ProxyHandler({}))

    def request(self, method: str, path: str, payload: Any = None) -> dict[str, Any]:
        method = method.upper()
        self.scope.check(method, path)
        if self.requests_made >= self.scope.max_requests:
            raise BudgetExceeded(
                f"request budget exhausted ({self.scope.max_requests})"
            )
        url = self.scope.base_url + "/" + path.lstrip("/")
        data = None
        headers = {"Accept": "application/json", **self._auth}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        started = time.perf_counter()
        self.requests_made += 1
        try:
            with self._opener.open(req, timeout=self.scope.timeout_s) as resp:
                status, raw = resp.status, resp.read(self.scope.max_body_bytes + 1)
        except urllib.error.HTTPError as err:
            status, raw = err.code, err.read(self.scope.max_body_bytes + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            return {
                "status": 0,
                "body": {"_error": f"{type(err).__name__}"},
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "transport_error": True,
            }
        return {
            "status": status,
            "body": _parse_body(raw[: self.scope.max_body_bytes]),
            "truncated": len(raw) > self.scope.max_body_bytes,
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "transport_error": False,
        }

    def reset(self) -> None:
        if self.scope.reset_path:
            self.request("POST", self.scope.reset_path, payload={})

    def run_steps(self, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Execute steps in order; `$step.field` bindings use live responses."""
        self.reset()
        step_results: dict[str, Any] = {}
        observations: list[dict[str, Any]] = []
        for step in steps:
            name = step["name"]
            try:
                path = resolve_bindings(step["path"], step_results)
                payload = resolve_bindings(step.get("json"), step_results)
            except (KeyError, IndexError, TypeError) as err:
                observations.append({
                    "name": name, "method": step["method"], "path": step["path"],
                    "request": scrub_sensitive(step.get("json")), "status": 0,
                    "body": {"_binding_error": str(err)[:200]},
                    "normalized": None, "binding_failed": True,
                    "intent": step.get("intent", ""),
                })
                step_results[name] = {}
                continue
            result = self.request(step["method"], str(path), payload)
            step_results[name] = result["body"]
            observations.append({
                "name": name,
                "method": step["method"].upper(),
                "path": str(path),
                "path_template": step["path"],
                "request": scrub_sensitive(payload),
                "status": result["status"],
                "body": scrub_sensitive(result["body"]),
                "normalized": normalize(scrub_sensitive(result["body"])),
                "latency_ms": result["latency_ms"],
                "truncated": result.get("truncated", False),
                "transport_error": result["transport_error"],
                "binding_failed": False,
                "intent": step.get("intent", ""),
            })
        return observations
