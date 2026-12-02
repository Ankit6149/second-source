"""Local HTTP API for the product workspace (`second-source serve`).

Loopback-only by default. Mirrors the /engine/v1 contract the product UI
already speaks, with the generic reconstructor behind it: the pinned
presets are reported honestly as served by the legacy engine script.
"""
from __future__ import annotations

import os
import threading
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}
_RUN_SEMAPHORE = threading.BoundedSemaphore(4)


def _engine_token() -> str:
    return os.environ.get("SECOND_SOURCE_ENGINE_TOKEN", "")


def _remote_allowed() -> bool:
    return os.environ.get("SECOND_SOURCE_ALLOW_REMOTE", "") == "1"

from .. import __version__
from .. import providers as _providers
from ..mcp_server import LEGACY_TARGETS
from .scope import GenericScope
from .service import InvestigationService


class CreateInvestigation(BaseModel):
    base_url: str
    name: str = "custom-api"
    allowed_paths: list[str] | None = None
    reset_path: str | None = None
    # NOTE: no auth_header_env here by design — env-var selection over
    # HTTP would let a caller exfiltrate operator secrets. Use the CLI
    # (--auth-env) for authenticated targets.
    allow_remote: bool = False
    authorization: str = ""
    require_approval_for_mutations: bool = False
    model_patch: bool = False
    provider: str | None = None
    run_immediately: bool = True


class CompareBody(BaseModel):
    steps: list[dict[str, Any]] = Field(max_length=40)


class ControlBody(BaseModel):
    command: str
    step: str | None = None


class ExportBody(BaseModel):
    out_dir: str


def ui_shape(report: dict[str, Any], svc: InvestigationService) -> dict[str, Any]:
    """Add the legacy workspace fields (status/stage/conformance) the
    product UI already renders, without hiding the native report."""
    state = report.get("state", "created")
    status = {"completed": "completed", "failed": "failed",
              "cancelled": "failed"}.get(state, "running")
    ver = report.get("verification") or {}
    routes: list[str] = []
    observations = 0
    if state == "completed":
        try:
            spec = svc.get_spec(report["id"])
            routes = [f"GET|POST {p}" for p in spec.get("collections", {})]
            routes += [f"{r['method']} {r['path']}"
                       for r in spec.get("standalone", [])]
            bundle = svc._load(report["id"], "verification.json")  # noqa: SLF001
            observations = len(bundle.get("heldout_reference", []))
        except Exception:
            pass
    divergences = []
    if ver.get("failed"):
        try:
            bundle = svc._load(report["id"], "verification.json")  # noqa: SLF001
            divergences = [f"{m['step']}: reference {m['reference_status']} "
                           f"vs candidate {m['candidate_status']}"
                           for m in bundle["result"]["mismatches"]][:20]
        except Exception:
            pass
    scope = report.get("scope") or {}
    return {
        **report,
        "status": status,
        "stage": state,
        "target": scope.get("name") or "generic-http",
        "base_url": scope.get("base_url"),
        "provenance": report.get("origin", "NON_AI"),
        "observations": {"count": observations},
        "compiled": {"routes": routes,
                     "provenance": report.get("origin", "NON_AI"),
                     "label": "generic evidence compiler"},
        "public_conformance": {
            "passed": ver.get("passed", 0), "total": ver.get("total", 0),
            "divergences": divergences} if ver else None,
        "held_out": {"status": ver.get("verdict", "pending"),
                     "reason": "held-out scenarios are generated with fresh "
                               "values and never shown to inference"} if ver else None,
        "model": {"called": report.get("origin") == "MODEL_PATCHED",
                  "mode": "byok-patch" if report.get("model_patch") else "none",
                  "accepted": report.get("origin") == "MODEL_PATCHED"},
    }


def create_app(service: InvestigationService | None = None) -> FastAPI:
    svc = service or InvestigationService()
    app = FastAPI(title="Second Source generic engine", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(127\.0\.0\.1|localhost)(:\d+)?",
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
    )

    @app.middleware("http")
    async def _loopback_guard(request: Request, call_next):
        # Host validation defeats DNS-rebinding from malicious websites;
        # an operator token (SECOND_SOURCE_ENGINE_TOKEN) is enforced
        # whenever configured.
        raw_host = (request.headers.get("host") or "").strip().lower()
        if raw_host.startswith("["):
            host = raw_host[1:].split("]", 1)[0]
        elif raw_host.count(":") == 1:
            host = raw_host.split(":", 1)[0]
        else:
            host = raw_host
        host = host.rstrip(".")
        if host not in _LOOPBACK_HOSTS:
            return JSONResponse(status_code=421,
                                content={"detail": "loopback Host required"})
        token = _engine_token()
        if token and request.url.path != "/engine/v1/health" \
                and request.method != "OPTIONS":
            import hmac as _hmac
            given = request.headers.get("authorization") or ""
            if not _hmac.compare_digest(given, f"Bearer {token}"):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "engine token required"})
        return await call_next(request)

    @app.get("/engine/v1/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "ok": True, "version": __version__,
                "engine": "generic", "model_calls": False,
                "muse_repair_targets": [],
                "auth_required": bool(_engine_token()),
                "remote_enabled": _remote_allowed(),
                "providers": _providers.available_providers()}

    @app.get("/engine/v1/targets")
    def targets() -> dict[str, Any]:
        return {"targets": [
            {"id": "generic-http", "kind": "generic",
             "name": "Custom local API",
             "description": "Any authorized local HTTP API with /openapi.json",
             "available": True},
            {"id": "demo-notes", "kind": "demo",
             "name": "Demo Notes API",
             "description": "Bundled reference; run `second-source demo`",
             "available": True},
            *[{"id": t["id"], "kind": "legacy-preset", "name": t["name"],
               "description": f"Measured {t['measured']}; served by {t['engine']}",
               "available": False,
               "unavailable_reason": "Start scripts/investigation_engine.py "
                                     "for pinned presets"}
              for t in LEGACY_TARGETS],
        ]}

    @app.post("/engine/v1/investigations", status_code=202)
    def create_investigation(body: CreateInvestigation) -> dict[str, Any]:
        if body.allow_remote and not _remote_allowed():
            raise HTTPException(
                status_code=400,
                detail="remote targets are disabled on this engine; the "
                       "operator must set SECOND_SOURCE_ALLOW_REMOTE=1")
        acquired = False
        if body.run_immediately:
            if not _RUN_SEMAPHORE.acquire(blocking=False):
                raise HTTPException(status_code=429,
                                    detail="engine busy; try again shortly")
            acquired = True
        try:
            scope = GenericScope(
                name=body.name, base_url=body.base_url,
                allowed_paths=tuple(body.allowed_paths or ["/**"]),
                reset_path=body.reset_path,
                allow_remote=body.allow_remote,
                authorization=body.authorization,
                require_approval_for_mutations=(
                    body.require_approval_for_mutations))
            created = svc.create(scope)
        except Exception as err:
            if acquired:
                _RUN_SEMAPHORE.release()
            raise HTTPException(status_code=400,
                                detail=f"{type(err).__name__}: {err}"[:400])
        if body.run_immediately:
            # Acquire was done before create() above; guard the thread
            # start so a failure cannot leak the semaphore slot.
            def _run() -> None:
                try:
                    svc.run(created["id"], model_patch=body.model_patch,
                            provider=body.provider)
                finally:
                    _RUN_SEMAPHORE.release()

            try:
                threading.Thread(target=_run, daemon=True).start()
            except RuntimeError:
                _RUN_SEMAPHORE.release()
                raise HTTPException(status_code=503,
                                    detail="could not start run thread")
            created = {**created, "state": "queued"}
        return ui_shape(created, svc)

    @app.get("/engine/v1/investigations")
    def list_investigations() -> dict[str, Any]:
        return {"investigations": svc.list()}

    @app.get("/engine/v1/investigations/{inv_id}")
    def get_investigation(inv_id: str) -> dict[str, Any]:
        try:
            return ui_shape(svc.get(inv_id), svc)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="investigation not found")

    @app.get("/engine/v1/investigations/{inv_id}/candidate")
    def get_candidate(inv_id: str) -> dict[str, Any]:
        return get_spec(inv_id)

    @app.get("/engine/v1/investigations/{inv_id}/report",
             response_class=PlainTextResponse)
    def get_report(inv_id: str) -> str:
        return get_report_md(inv_id)

    @app.get("/engine/v1/investigations/{inv_id}/spec")
    def get_spec(inv_id: str) -> dict[str, Any]:
        try:
            return svc.get_spec(inv_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="spec not found")

    @app.get("/engine/v1/investigations/{inv_id}/report.md",
             response_class=PlainTextResponse)
    def get_report_md(inv_id: str) -> str:
        try:
            path = svc._dir(inv_id) / "report.md"  # noqa: SLF001 - same package
            return path.read_text(encoding="utf-8")
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="report not found")

    @app.post("/engine/v1/investigations/{inv_id}/compare")
    def compare(inv_id: str, body: CompareBody) -> dict[str, Any]:
        if not _RUN_SEMAPHORE.acquire(blocking=False):
            raise HTTPException(status_code=429,
                                detail="engine busy; try again shortly")
        try:
            return svc.compare(inv_id, body.steps)
        except (FileNotFoundError, ValueError) as err:
            raise HTTPException(status_code=404, detail=str(err)[:300])
        finally:
            _RUN_SEMAPHORE.release()

    @app.post("/engine/v1/investigations/{inv_id}/control")
    def control(inv_id: str, body: ControlBody) -> dict[str, Any]:
        if body.command.strip().lower() not in (
                "pause", "resume", "cancel", "approve", "approve_all"):
            raise HTTPException(
                status_code=400,
                detail=f"unknown control command: {body.command!r}")
        try:
            return svc.set_control(inv_id, body.command, step=body.step)
        except FileNotFoundError:
            raise HTTPException(status_code=404,
                                detail="investigation not found")
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)[:300])

    @app.get("/engine/v1/investigations/{inv_id}/events")
    def events(inv_id: str) -> dict[str, Any]:
        try:
            svc.get(inv_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404,
                                detail="investigation not found")
        return {"events": svc.list_events(inv_id)}

    @app.post("/engine/v1/investigations/{inv_id}/check")
    def check(inv_id: str) -> dict[str, Any]:
        if not _RUN_SEMAPHORE.acquire(blocking=False):
            raise HTTPException(status_code=429,
                                detail="too many concurrent runs")
        try:
            return svc.check(inv_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404,
                                detail="investigation not found")
        except Exception as err:
            raise HTTPException(status_code=400, detail=str(err)[:300])
        finally:
            _RUN_SEMAPHORE.release()

    @app.post("/engine/v1/investigations/{inv_id}/export")
    def export(inv_id: str, body: ExportBody) -> dict[str, Any]:
        try:
            return svc.export_project(inv_id, body.out_dir)
        except FileExistsError as err:
            raise HTTPException(status_code=409, detail=str(err)[:400])
        except (FileNotFoundError, ValueError) as err:
            raise HTTPException(status_code=404, detail=str(err)[:300])

    return app


app = create_app()
