"""Investigation service: the one engine entry point for CLI, MCP, HTTP.

An investigation discovers routes (OpenAPI), runs the probe wave,
compiles a spec, verifies the candidate on held-out scenarios, and
optionally admits one BYOK model patch on measured improvement.
All artifacts persist under a run directory as plain JSON/Markdown.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import providers
from .candidate import run_candidate_steps
from .client import ReferenceClient
from .infer import infer_spec
from .plan import build_plans, routes_from_openapi, slug
from .scope import GenericScope, ScopeViolation
from .verify import compare_runs


class RunCancelled(Exception):
    """Raised inside a run when the operator cancels it interactively."""


def default_runs_root() -> Path:
    return Path.home() / ".second-source" / "investigations"


def _mutate_steps(steps: list[dict], seed: int) -> list[dict]:
    """Held-out variants of operator steps: fresh string values, same shape.

    Custom steps must never double as their own held-out set: inference
    sees the originals, verification runs these mutated copies against
    both sides, so memorized values cannot produce a false match.
    """
    import copy as _copy

    def mutate(value: Any) -> Any:
        if isinstance(value, str) and not value.startswith("$"):
            return f"{value}-h{seed % 997}"
        if isinstance(value, dict):
            return {k: mutate(v) for k, v in value.items()}
        if isinstance(value, list):
            return [mutate(v) for v in value]
        return value

    out = []
    for step in steps:
        clone = _copy.deepcopy(step)
        if "json" in clone:
            clone["json"] = mutate(clone["json"])
        out.append(clone)
    return out


def _auth_boundary_steps(collections: list[dict], probe: list[dict],
                         heldout: list[dict]) -> tuple[list[dict], list[dict]]:
    """Anonymous-vs-authenticated boundary probes per collection.

    Added only when the scope carries credentials: the default actor is
    authenticated, so an explicit anonymous actor is what proves whether
    the collection actually requires auth (and at which status).
    """
    probe_by_name = {s["name"]: s for s in probe}
    held_by_name = {s["name"]: s for s in heldout}
    add_probe: list[dict] = []
    add_held: list[dict] = []
    for coll in collections:
        path = coll["collection"]
        c = slug(path)
        add_probe.append({"name": f"{c}_anon_list", "method": "GET",
                          "path": path, "actor": "anonymous",
                          "intent": "anonymous access boundary (list)"})
        create = probe_by_name.get(f"{c}_create_a")
        if create is not None and isinstance(create.get("json"), dict):
            add_probe.append({"name": f"{c}_anon_create", "method": "POST",
                              "path": path, "actor": "anonymous",
                              "json": copy.deepcopy(create["json"]),
                              "intent": "anonymous access boundary (create)"})
        add_held.append({"name": f"{c}_h_anon_list", "method": "GET",
                         "path": path, "actor": "anonymous",
                         "intent": "heldout anonymous boundary (list)"})
        held_create = held_by_name.get(f"{c}_h_create_x")
        if held_create is not None and isinstance(held_create.get("json"), dict):
            add_held.append({"name": f"{c}_h_anon_create", "method": "POST",
                             "path": path, "actor": "anonymous",
                             "json": copy.deepcopy(held_create["json"]),
                             "intent": "heldout anonymous boundary (create)"})
    return add_probe, add_held


def _isolation_steps(collections: list[dict], personas: tuple,
                     probe: list[dict], heldout: list[dict]
                     ) -> tuple[list[dict], list[dict]]:
    """Per-user isolation probes: default actor creates; persona reads.

    If the persona is denied (403/404) an item the default actor just
    created, isolation is per-user; if the read succeeds, data is
    shared. Inference reads the first persona's canonical step names.
    """
    probe_by_name = {s["name"]: s for s in probe}
    held_by_name = {s["name"]: s for s in heldout}
    add_probe: list[dict] = []
    add_held: list[dict] = []

    def _uniquify(payload: dict, tag: str) -> dict:
        clone = copy.deepcopy(payload)
        for key, val in clone.items():
            if isinstance(val, str) and val:
                clone[key] = f"{val}-{tag}"
                break
        return clone

    for coll in collections:
        path, item = coll["collection"], coll["item"]
        c = slug(path)
        for index, persona in enumerate(personas):
            suffix = "" if index == 0 else f"_{slug(persona.name)}"
            mine = probe_by_name.get(f"{c}_create_b")
            if mine is not None and isinstance(mine.get("json"), dict):
                mine_name = f"{c}_iso_create_mine{suffix}"
                add_probe.append({"name": mine_name, "method": "POST",
                                  "path": path,
                                  "json": _uniquify(mine["json"], "iso"),
                                  "intent": "isolation: default creates"})
                if item:
                    item_path = re.sub(r"\{[^}]+\}", f"${mine_name}.$id", item)
                    add_probe.append(
                        {"name": f"{c}_iso_get_other{suffix}",
                         "method": "GET", "path": item_path,
                         "actor": persona.name,
                         "intent": "isolation: other user reads mine"})
                add_probe.append(
                    {"name": f"{c}_iso_list_other{suffix}", "method": "GET",
                     "path": path, "actor": persona.name,
                     "intent": "isolation: other user lists"})
            held_mine = held_by_name.get(f"{c}_h_create_y")
            if held_mine is not None and isinstance(held_mine.get("json"), dict):
                mine_name = f"{c}_h_iso_create_mine{suffix}"
                add_held.append({"name": mine_name, "method": "POST",
                                 "path": path,
                                 "json": _uniquify(held_mine["json"], "hiso"),
                                 "intent": "heldout isolation: default creates"})
                if item:
                    item_path = re.sub(r"\{[^}]+\}", f"${mine_name}.$id", item)
                    add_held.append(
                        {"name": f"{c}_h_iso_get_other{suffix}",
                         "method": "GET", "path": item_path,
                         "actor": persona.name,
                         "intent": "heldout isolation: other reads mine"})
                add_held.append(
                    {"name": f"{c}_h_iso_list_other{suffix}",
                     "method": "GET", "path": path, "actor": persona.name,
                     "intent": "heldout isolation: other lists"})
    return add_probe, add_held


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _contains_token(value: Any, token: str) -> bool:
    if isinstance(value, str):
        return token in value
    if isinstance(value, dict):
        return any(_contains_token(v, token) for v in value.values())
    if isinstance(value, list):
        return any(_contains_token(v, token) for v in value)
    return False


def _exact_markers(value: Any) -> list[Any]:
    markers: list[Any] = []
    if isinstance(value, dict):
        for item in value.values():
            markers.extend(_exact_markers(item))
    elif isinstance(value, list):
        for item in value:
            markers.extend(_exact_markers(item))
    elif isinstance(value, str) and len(value) >= 3:
        markers.append(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        markers.append(value)
    return markers


def _contains_exact(value: Any, marker: Any) -> bool:
    if type(value) is type(marker) and value == marker:
        return True
    if isinstance(value, dict):
        return any(_contains_exact(v, marker) for v in value.values())
    if isinstance(value, list):
        return any(_contains_exact(v, marker) for v in value)
    return False


class InvestigationService:
    _control_poll_s = 0.05

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else default_runs_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self._event_lock = threading.Lock()

    # -- storage ------------------------------------------------------
    def _dir(self, inv_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", inv_id):
            raise ValueError("invalid investigation id")
        return self.root / inv_id

    def _save(self, inv_id: str, name: str, payload: Any) -> None:
        path = self._dir(inv_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        content = payload if isinstance(payload, str) else json.dumps(
            payload, indent=2, default=str)
        # Atomic replace: interactive control/UI threads poll these
        # files while a run writes them; they must never observe a
        # truncated half-written document. Windows refuses replace
        # while a reader holds the destination open, so retry briefly
        # and fall back to a direct write (readers retry on decode).
        tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
        tmp.write_text(content, encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 9:
                    path.write_text(content, encoding="utf-8")
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
                    return
                time.sleep(0.02)

    def _load(self, inv_id: str, name: str) -> Any:
        path = self._dir(inv_id) / name
        if not path.exists():
            raise FileNotFoundError(f"{name} not found for {inv_id}")
        last_err: Exception | None = None
        for _ in range(6):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, PermissionError) as err:
                # A concurrent writer (run thread vs control/UI thread)
                # can briefly lock or truncate the file on Windows.
                last_err = err
                time.sleep(0.03)
        raise last_err if last_err else ValueError(f"unreadable {name}")

    def _emit_event(self, inv_id: str, kind: str, **data: Any) -> None:
        """Append one timeline event (never bodies or secret values)."""
        record = {"ts": _now(), "kind": kind, **data}
        try:
            with self._event_lock:
                with (self._dir(inv_id) / "events.jsonl").open(
                        "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, default=str) + "\n")
        except (OSError, ValueError):
            pass

    def list_events(self, inv_id: str, limit: int = 500) -> list[dict[str, Any]]:
        path = self._dir(inv_id) / "events.jsonl"
        if not path.exists():
            return []
        events: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return events[-limit:]

    def _set_state(self, inv_id: str, state: str, **extra: Any) -> dict:
        try:
            report = self._load(inv_id, "report.json")
        except FileNotFoundError:
            report = {"id": inv_id, "created_at": _now()}
        report.update({"state": state, "updated_at": _now(), **extra})
        self._save(inv_id, "report.json", report)
        self._emit_event(inv_id, "state", state=state)
        return report

    # -- interactive control -----------------------------------------
    def get_control(self, inv_id: str) -> dict[str, Any]:
        try:
            control = self._load(inv_id, "control.json")
        except FileNotFoundError:
            return {"command": "run", "approved": []}
        control.setdefault("command", "run")
        control.setdefault("approved", [])
        control.setdefault("approve_all", False)
        return control

    def set_control(self, inv_id: str, command: str,
                    step: str | None = None) -> dict[str, Any]:
        self.get(inv_id)  # 404/ValueError surface for unknown ids
        cmd = command.strip().lower()
        if cmd not in ("pause", "resume", "cancel", "approve", "approve_all"):
            raise ValueError(f"unknown control command: {command!r}")
        control = self.get_control(inv_id)
        if cmd == "approve_all":
            control["approve_all"] = True
        elif cmd == "approve":
            if not step:
                raise ValueError("approve requires a step name")
            if step not in control["approved"]:
                control["approved"].append(step)
        elif cmd == "resume":
            control["command"] = "run"
        else:
            control["command"] = cmd
        self._save(inv_id, "control.json", control)
        self._emit_event(inv_id, "control", command=cmd, step=step)
        return {"id": inv_id, "control": control}

    def _control_gate(self, inv_id: str, step: dict | None, phase: str,
                      scope: GenericScope) -> None:
        """Block while paused / awaiting approval; raise on cancel.

        Operator-configured infrastructure (login, reset hook) is not
        gated; target mutations are, when the scope requires approval.
        """
        while True:
            control = self.get_control(inv_id)
            if control["command"] == "cancel":
                raise RunCancelled("cancelled by operator")
            try:
                state = self.get(inv_id).get("state", "")
            except FileNotFoundError:
                state = ""
            if control["command"] == "pause":
                if state != "paused":
                    self._set_state(inv_id, "paused")
                time.sleep(self._control_poll_s)
                continue
            if step is not None and scope.require_approval_for_mutations \
                    and not control.get("approve_all") \
                    and step["method"].upper() != "GET" \
                    and step["name"] not in control["approved"]:
                pending = {"name": step["name"],
                           "method": step["method"].upper(),
                           "path": step["path"],
                           "actor": step.get("actor", "default")}
                if state != "waiting_for_approval":
                    self._set_state(inv_id, "waiting_for_approval",
                                    pending_step=pending)
                time.sleep(self._control_poll_s)
                continue
            if state in ("paused", "waiting_for_approval"):
                self._set_state(inv_id, phase, pending_step=None)
            return

    def _await_reauth(self, inv_id: str, actor: str) -> None:
        """Pause the run while the operator restores a session.

        Entered from the client on a 401 for an authenticated actor.
        The operator re-runs capture-session or fixes credentials,
        then resumes; the client then re-authenticates and retries the
        rejected request once (a 401 means it never executed).
        """
        try:
            previous = self.get(inv_id).get("state", "probing")
        except FileNotFoundError:
            previous = "probing"
        if previous in ("waiting_for_human_auth", "paused",
                        "waiting_for_approval"):
            previous = "probing"
        control = self.get_control(inv_id)
        control["command"] = "awaiting_auth"
        self._save(inv_id, "control.json", control)
        self._set_state(inv_id, "waiting_for_human_auth",
                        pending_auth={"actor": actor})
        self._emit_event(inv_id, "auth_expired", actor=actor)
        while True:
            current = self.get_control(inv_id)
            if current["command"] == "cancel":
                raise RunCancelled("cancelled by operator")
            if current["command"] == "run":
                break
            time.sleep(self._control_poll_s)
        self._emit_event(inv_id, "auth_resumed", actor=actor)
        self._set_state(inv_id, previous, pending_auth=None)

    # -- public API ---------------------------------------------------
    def create(self, scope: GenericScope) -> dict[str, Any]:
        scope.validate_target()
        inv_id = ("inv-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
                  + "-" + secrets.token_hex(3))
        self._dir(inv_id).mkdir(parents=True, exist_ok=True)
        self._save(inv_id, "scope.json", scope.model_dump())
        self._save(inv_id, "control.json", {"command": "run", "approved": []})
        return self._set_state(inv_id, "created",
                               scope=scope.public_dict(), origin="NON_AI")

    def get(self, inv_id: str) -> dict[str, Any]:
        return self._load(inv_id, "report.json")

    def list(self) -> list[dict[str, Any]]:
        rows = []
        for child in sorted(self.root.iterdir(), reverse=True):
            report_path = child / "report.json"
            if report_path.exists():
                try:
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    rows.append({"id": report.get("id", child.name),
                                 "state": report.get("state"),
                                 "target": (report.get("scope") or {}).get("base_url"),
                                 "score": (report.get("verification") or {}).get("score"),
                                 "created_at": report.get("created_at")})
                except (json.JSONDecodeError, OSError):
                    continue
        return rows

    def get_spec(self, inv_id: str) -> dict[str, Any]:
        return self._load(inv_id, "spec.json")

    def _filter_steps(self, scope: GenericScope,
                      steps: list[dict]) -> tuple[list[dict], list[str]]:
        kept, skipped = [], []
        for step in steps:
            concrete = re.sub(r"\$[\w-]+\.\$?[\w.]+", "1", step["path"])
            concrete = re.sub(r"\{[^}]+\}", "1", concrete)
            try:
                scope.check(step["method"], concrete)
                kept.append(step)
            except ScopeViolation:
                skipped.append(step["name"])
        return kept, skipped

    def _prove_reset(self, client: ReferenceClient,
                     steps: list[dict], gate=None) -> dict[str, Any]:
        """Canary proof that the reset hook really clears state.

        Creates a uniquely-marked record, confirms it is visible, resets,
        and confirms it is gone. A reset hook that merely reports success
        (or a target where no canary can be established) fails closed:
        held-out results against contaminated state would be meaningless.
        """
        create_step = next(
            (s for s in steps
             if s["method"].upper() == "POST"
             and isinstance(s.get("json"), dict)
             and "$" not in s["path"] and "{" not in s["path"]),
            None)
        if create_step is None:
            raise ScopeViolation(
                "reset proof failed: no create step available for a canary")
        path = create_step["path"]
        payload = copy.deepcopy(create_step["json"])

        def _ok(result: dict) -> bool:
            return (not result.get("transport_error")
                    and 200 <= result["status"] < 300)

        token = f"sscanary-{secrets.token_hex(4)}"
        token_payload = copy.deepcopy(payload)
        injected = False
        for key, val in token_payload.items():
            if isinstance(val, str) and val and not val.startswith("$"):
                token_payload[key] = f"{val}-{token}"
                injected = True
                break
        if injected:
            client.reset()
            if gate is not None:
                gate({"name": "reset_canary_create", "method": "POST",
                      "path": path})
            created = client.request("POST", path, token_payload)
            if _ok(created):
                listed = client.request("GET", path)
                if _ok(listed) and _contains_token(listed["body"], token):
                    client.reset()
                    after = client.request("GET", path)
                    if _ok(after) and _contains_token(after["body"], token):
                        raise ScopeViolation(
                            "reset proof failed: canary record still visible "
                            "after reset (reset hook does not clear state)")
                    if _ok(after):
                        return {"status": "proven", "method": "token_canary",
                                "path": path}
        client.reset()
        if gate is not None:
            gate({"name": "reset_canary_create_fallback", "method": "POST",
                  "path": path})
        created = client.request("POST", path, payload)
        if not _ok(created):
            raise ScopeViolation(
                "reset proof failed: canary create did not succeed "
                f"(status {created['status']})")
        listed = client.request("GET", path)
        markers = [m for m in _exact_markers(created["body"])
                   if _ok(listed) and _contains_exact(listed["body"], m)]
        if not markers:
            raise ScopeViolation(
                "reset proof failed: canary record not visible in listing")
        client.reset()
        after = client.request("GET", path)
        if _ok(after) and any(_contains_exact(after["body"], m) for m in markers):
            raise ScopeViolation(
                "reset proof failed: canary record still visible after reset "
                "(reset hook does not clear state)")
        if not _ok(after):
            raise ScopeViolation("reset proof failed: post-reset listing failed")
        return {"status": "proven", "method": "exact_canary", "path": path}

    def run(self, inv_id: str, *, seed: int = 7, model_patch: bool = False,
            provider: str | None = None,
            custom_steps: list[dict] | None = None) -> dict[str, Any]:
        scope = GenericScope(**self._load(inv_id, "scope.json"))
        try:
            return self._run_inner(inv_id, scope, seed=seed,
                                   model_patch=model_patch, provider=provider,
                                   custom_steps=custom_steps)
        except RunCancelled:
            return self._set_state(inv_id, "cancelled", pending_step=None,
                                   error="cancelled by operator")
        except Exception as err:  # fail honest, never fake a result
            return self._set_state(inv_id, "failed", pending_step=None,
                                   error=f"{type(err).__name__}: {err}"[:500])

    def _run_inner(self, inv_id: str, scope: GenericScope, *, seed: int,
                   model_patch: bool, provider: str | None,
                   custom_steps: list[dict] | None) -> dict[str, Any]:
        client = ReferenceClient(scope)
        client.reauth_handler = (
            lambda actor: self._await_reauth(inv_id, actor))

        def _device_code(actor: str, info: dict) -> None:
            self._set_state(inv_id, "waiting_for_human_auth",
                            pending_auth={"actor": actor, **info})
            self._emit_event(inv_id, "device_code", actor=actor, **info)

        client.set_device_code_handler(_device_code)
        client.authenticate()
        self._set_state(inv_id, "discovering")
        routes: list[dict[str, Any]] = []
        try:
            doc_probe = client.request("GET", "/openapi.json")
            if doc_probe["status"] == 200 and isinstance(doc_probe["body"], dict):
                routes = routes_from_openapi(doc_probe["body"])
        except ScopeViolation:
            routes = []
        # The operator's own reset hook is infrastructure, not a target route.
        if scope.reset_path:
            routes = [r for r in routes if r["path"] != scope.reset_path]
        if scope.login_path:
            routes = [r for r in routes if r["path"] != scope.login_path]
        if scope.device_authorization_path:
            routes = [r for r in routes
                      if r["path"] != scope.device_authorization_path]
        plans = build_plans(routes, seed=seed)
        probe = list(plans["probe"])
        heldout = list(plans["heldout"])
        if custom_steps:
            if probe:
                # Operator steps extend the probe wave; generated held-out
                # scenarios stay untouched and unseen by inference.
                probe = probe + list(custom_steps)
            else:
                # No OpenAPI structure: custom steps are the only probes,
                # so held-out verification uses value-mutated copies.
                probe = list(custom_steps)
                heldout = _mutate_steps(custom_steps, seed + 7919)
        if scope.auth_header_env or scope.login_path:
            add_probe, add_held = _auth_boundary_steps(
                plans["collections"], probe, heldout)
            probe = probe + add_probe
            heldout = heldout + add_held
        if scope.personas:
            add_probe, add_held = _isolation_steps(
                plans["collections"], scope.personas, probe, heldout)
            probe = probe + add_probe
            heldout = heldout + add_held
        probe, skipped_probe = self._filter_steps(scope, probe)
        heldout, skipped_held = self._filter_steps(scope, heldout)
        if not probe:
            return self._set_state(
                inv_id, "failed",
                error="no probe steps available: target exposes no "
                      "/openapi.json in scope and no custom steps were given",
                routes_discovered=[f"{r['method']} {r['path']}" for r in routes])
        from .normalize import scrub_sensitive as _scrub
        self._save(inv_id, "steps.json", {
            "probe": _scrub(probe), "heldout": _scrub(heldout),
            "skipped_probe": skipped_probe,
            "skipped_heldout": skipped_held})
        def _gate(step: dict, phase: str) -> None:
            self._control_gate(inv_id, step, phase, scope)

        def _observed(phase: str):
            def _record(obs: dict) -> None:
                self._emit_event(
                    inv_id, "step_observed", phase=phase,
                    name=obs.get("name"), method=obs.get("method"),
                    path=obs.get("path_template", obs.get("path")),
                    status=obs.get("status"),
                    actor=obs.get("actor", "default"))
            return _record

        reset_proof = (self._prove_reset(
            client, probe,
            gate=lambda s: _gate(s, "probing"))
            if scope.reset_path else {"status": "not_configured"})
        self._set_state(inv_id, "probing",
                        routes_discovered=[f"{r['method']} {r['path']}" for r in routes],
                        reset_proof=reset_proof)
        probe_obs = client.run_steps(
            probe, gate=lambda s: _gate(s, "probing"),
            on_observation=_observed("probe"))
        self._save(inv_id, "observations.json", probe_obs)
        self._control_gate(inv_id, None, "inferring", scope)
        self._set_state(inv_id, "inferring")
        spec = infer_spec(target_name=scope.name, base_url=scope.base_url,
                          collections=plans["collections"],
                          standalone=plans["standalone"],
                          observations=probe_obs)
        self._set_state(inv_id, "verifying")
        held_ref = client.run_steps(
            heldout, gate=lambda s: _gate(s, "verifying"),
            on_observation=_observed("heldout"))
        self._control_gate(inv_id, None, "verifying", scope)
        verification = compare_runs(held_ref, run_candidate_steps(spec, heldout))
        origin, patch_info = "NON_AI", None
        if model_patch and verification["failed"]:
            patch_info = self._try_model_patch(
                spec, probe_obs, heldout, held_ref, verification, provider)
            if patch_info and patch_info.pop("kept", False):
                spec = patch_info.pop("patched_spec")
                verification = patch_info.pop("verification")
                origin = "MODEL_PATCHED"
        self._save(inv_id, "spec.json", spec)
        self._save(inv_id, "verification.json",
                   {"heldout_reference": held_ref, "result": verification})
        report = self._set_state(
            inv_id, "completed", origin=origin, pending_step=None,
            verification={k: verification[k] for k in
                          ("verdict", "passed", "failed", "indeterminate",
                           "total", "determinate", "determinate_rate", "score")},
            reset_proof=reset_proof,
            hypotheses=spec.get("hypotheses", []),
            unknowns=spec.get("unknowns", []),
            requests_made=client.requests_made,
            spec_sha256=_digest(spec), model_patch=patch_info)
        self._save(inv_id, "report.md", render_report_markdown(
            report, spec, verification))
        return report

    def _try_model_patch(self, spec, probe_obs, heldout, held_ref,
                         verification, provider):
        categories = [
            {"intent": m["intent"], "reference_status": m["reference_status"],
             "candidate_status": m["candidate_status"]}
            for m in verification["mismatches"]]
        public = json.dumps({
            "probe_observations": [
                {"name": o["name"], "method": o["method"],
                 "path": o.get("path_template", o["path"]),
                 "request": o.get("request"), "status": o["status"],
                 "response_normalized": o.get("normalized")}
                for o in probe_obs],
            "mismatch_categories": categories}, default=str)
        try:
            proposal = providers.propose_patch(
                spec=spec, public_summary=public, provider=provider)
            patched = providers.apply_patch(spec, proposal["ops"])
        except providers.ProviderError as err:
            return {"attempted": True, "kept": False, "error": str(err)[:300]}
        recheck = compare_runs(held_ref, run_candidate_steps(patched, heldout))
        kept = (recheck["passed"] > verification["passed"]
                and recheck["failed"] < verification["failed"])
        info = {"attempted": True, "kept": kept,
                "provider": proposal["provider"], "model": proposal["model"],
                "response_id": proposal["response_id"],
                "ops": proposal["ops"],
                "score_before": verification["score"],
                "score_after": recheck["score"]}
        if kept:
            info["patched_spec"] = patched
            info["verification"] = recheck
        return info

    def compare(self, inv_id: str, steps: list[dict]) -> dict[str, Any]:
        """Ad-hoc public comparison: live reference vs stored candidate."""
        scope = GenericScope(**self._load(inv_id, "scope.json"))
        spec = self.get_spec(inv_id)
        bounded = list(steps)[:40]
        kept, skipped = self._filter_steps(scope, bounded)
        if len(steps) > 40:
            skipped = skipped + [f"truncated:{len(steps) - 40}"]
        client = ReferenceClient(scope)
        reference = client.run_steps(kept)
        result = compare_runs(reference, run_candidate_steps(spec, kept))
        return {"investigation": inv_id, "skipped": skipped, **result}

    def check(self, inv_id: str) -> dict[str, Any]:
        """Regression gate: replay the stored held-out cases against the
        live reference and the stored candidate, and compare with the
        baseline recorded at investigation time.

        This re-probes the (disposable) target and resets it like a run
        does. It never rewrites the baseline: the result lands in
        ``check.json`` and `regression` flags any drop in passes or
        rise in failures versus baseline.
        """
        scope = GenericScope(**self._load(inv_id, "scope.json"))
        scope.validate_target()
        spec = self.get_spec(inv_id)
        report = self.get(inv_id)
        baseline = report.get("verification") or {}
        heldout = self._load(inv_id, "steps.json").get("heldout", [])
        client = ReferenceClient(scope)
        client.authenticate()
        reference = client.run_steps(heldout)
        result = compare_runs(reference, run_candidate_steps(spec, heldout))
        regression = (
            int(result.get("passed", 0)) < int(baseline.get("passed", 0))
            or int(result.get("failed", 0)) > int(baseline.get("failed", 0)))
        payload = {
            "investigation": inv_id,
            "checked_at": _now(),
            "baseline_score": baseline.get("score"),
            "regression": regression,
            **result,
        }
        self._save(inv_id, "check.json", payload)
        self._emit_event(inv_id, "check",
                         verdict=result.get("verdict"),
                         regression=regression)
        return payload

    def export_project(self, inv_id: str, out_dir: str,
                       overwrite: bool = False) -> dict[str, Any]:
        from .emit import emit_project

        spec = self.get_spec(inv_id)
        bundle = self._load(inv_id, "verification.json")
        steps = self._load(inv_id, "steps.json")
        report = self.get(inv_id)
        files = emit_project(out_dir=out_dir, spec=spec,
                             verification=bundle["result"],
                             public_steps=steps.get("probe", []),
                             public_observations=self._load(
                                 inv_id, "observations.json"),
                             investigation_id=inv_id,
                             origin=report.get("origin", "NON_AI"),
                             overwrite=overwrite)
        return {"investigation": inv_id, "out_dir": str(Path(out_dir)),
                "files": files}


def render_report_markdown(report: dict, spec: dict,
                           verification: dict) -> str:
    lines = [
        f"# Second Source evidence report — {report.get('id')}",
        "",
        f"- Target: `{(report.get('scope') or {}).get('base_url')}`",
        f"- Origin: **{report.get('origin')}** "
        "(NON_AI = deterministic compiler, no model call)",
        f"- Held-out verification: **{verification['score']}** "
        f"({verification['verdict']}; {verification['failed']} failed, "
        f"{verification['indeterminate']} indeterminate)",
        f"- Spec SHA-256: `{report.get('spec_sha256')}`",
        f"- Requests made: {report.get('requests_made')}",
        "",
        "## Proven hypotheses",
        *[f"- {h}" for h in spec.get("hypotheses", [])],
        "",
        "## Unknowns (not proven; do not assume)",
        *[f"- {u}" for u in spec.get("unknowns", [])],
        "",
        "## Mismatches",
    ]
    if verification["mismatches"]:
        for m in verification["mismatches"]:
            lines.append(
                f"- `{m['step']}` ({m['intent']}): reference "
                f"{m['reference_status']} vs candidate {m['candidate_status']}")
    else:
        lines.append("- None on the measured held-out cases.")
    lines += ["", "_A score covers only the measured cases, this reference, "
              "and this spec digest. It is not a claim of full equivalence._"]
    return "\n".join(lines) + "\n"

