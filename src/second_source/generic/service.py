"""Investigation service: the one engine entry point for CLI, MCP, HTTP.

An investigation discovers routes (OpenAPI), runs the probe wave,
compiles a spec, verifies the candidate on held-out scenarios, and
optionally admits one BYOK model patch on measured improvement.
All artifacts persist under a run directory as plain JSON/Markdown.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import providers
from .candidate import run_candidate_steps
from .client import ReferenceClient
from .infer import infer_spec
from .plan import build_plans, routes_from_openapi
from .scope import GenericScope, ScopeViolation
from .verify import compare_runs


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


def _digest(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class InvestigationService:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else default_runs_root()
        self.root.mkdir(parents=True, exist_ok=True)

    # -- storage ------------------------------------------------------
    def _dir(self, inv_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", inv_id):
            raise ValueError("invalid investigation id")
        return self.root / inv_id

    def _save(self, inv_id: str, name: str, payload: Any) -> None:
        path = self._dir(inv_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(payload, str):
            path.write_text(payload, encoding="utf-8")
        else:
            path.write_text(json.dumps(payload, indent=2, default=str),
                            encoding="utf-8")

    def _load(self, inv_id: str, name: str) -> Any:
        path = self._dir(inv_id) / name
        if not path.exists():
            raise FileNotFoundError(f"{name} not found for {inv_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _set_state(self, inv_id: str, state: str, **extra: Any) -> dict:
        try:
            report = self._load(inv_id, "report.json")
        except FileNotFoundError:
            report = {"id": inv_id, "created_at": _now()}
        report.update({"state": state, "updated_at": _now(), **extra})
        self._save(inv_id, "report.json", report)
        return report

    # -- public API ---------------------------------------------------
    def create(self, scope: GenericScope) -> dict[str, Any]:
        scope.validate_target()
        inv_id = ("inv-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
                  + "-" + secrets.token_hex(3))
        self._dir(inv_id).mkdir(parents=True, exist_ok=True)
        self._save(inv_id, "scope.json", scope.model_dump())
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

    def run(self, inv_id: str, *, seed: int = 7, model_patch: bool = False,
            provider: str | None = None,
            custom_steps: list[dict] | None = None) -> dict[str, Any]:
        scope = GenericScope(**self._load(inv_id, "scope.json"))
        try:
            return self._run_inner(inv_id, scope, seed=seed,
                                   model_patch=model_patch, provider=provider,
                                   custom_steps=custom_steps)
        except Exception as err:  # fail honest, never fake a result
            return self._set_state(inv_id, "failed",
                                   error=f"{type(err).__name__}: {err}"[:500])

    def _run_inner(self, inv_id: str, scope: GenericScope, *, seed: int,
                   model_patch: bool, provider: str | None,
                   custom_steps: list[dict] | None) -> dict[str, Any]:
        client = ReferenceClient(scope)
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
        self._set_state(inv_id, "probing",
                        routes_discovered=[f"{r['method']} {r['path']}" for r in routes])
        probe_obs = client.run_steps(probe)
        self._save(inv_id, "observations.json", probe_obs)
        self._set_state(inv_id, "inferring")
        spec = infer_spec(target_name=scope.name, base_url=scope.base_url,
                          collections=plans["collections"],
                          standalone=plans["standalone"],
                          observations=probe_obs)
        self._set_state(inv_id, "verifying")
        held_ref = client.run_steps(heldout)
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
            inv_id, "completed", origin=origin,
            verification={k: verification[k] for k in
                          ("verdict", "passed", "failed", "indeterminate",
                           "total", "score")},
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

