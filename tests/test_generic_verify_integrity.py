"""P0 verification-integrity regressions for the generic engine.

These lock the fail-closed verdict semantics: a missing or broken
candidate step is a failure (never indeterminate), any indeterminate
step blocks a match verdict, and a reset hook that lies about clearing
state must stop the run instead of contaminating held-out results.
"""
from __future__ import annotations

import threading
import time
import urllib.request

import pytest
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel

from second_source.generic.client import ReferenceClient
from second_source.generic.scope import GenericScope, ScopeViolation
from second_source.generic.service import InvestigationService
from second_source.generic.verify import compare_runs


def _row(name, status=200, body=None, **extra):
    row = {"name": name, "status": status, "body": body if body is not None else {"ok": True}}
    row.update(extra)
    return row


def test_missing_candidate_step_is_failed_not_indeterminate():
    ref = [_row("a"), _row("b")]
    cand = [_row("a")]
    result = compare_runs(ref, cand)
    assert result["failed"] == 1
    assert result["indeterminate"] == 0
    assert result["verdict"] == "partial_match"
    missing = [d for d in result["details"] if d["step"] == "b"][0]
    assert missing["result"] == "failed"


def test_candidate_binding_failure_is_failed():
    ref = [_row("a")]
    cand = [_row("a", status=0, body={"_binding_error": "x"}, binding_failed=True)]
    result = compare_runs(ref, cand)
    assert result["failed"] == 1
    assert result["verdict"] == "cannot_verify"


def test_indeterminate_blocks_match_verdict_and_reports_determinate_rate():
    ref = [_row("a"), _row("b", status=0, transport_error=True)]
    cand = [_row("a"), _row("b")]
    result = compare_runs(ref, cand)
    assert result["passed"] == 1
    assert result["indeterminate"] == 1
    assert result["verdict"] == "partial_match"
    assert result["determinate"] == 1
    assert result["determinate_rate"] == 0.5


def test_all_determinate_passes_still_match():
    ref = [_row("a"), _row("b", status=201, body={"id": 1})]
    cand = [_row("a"), _row("b", status=201, body={"id": 99})]
    result = compare_runs(ref, cand)
    assert result["verdict"] == "match_on_measured_cases"
    assert result["determinate_rate"] == 1.0


def test_reset_hook_failure_status_fails_closed():
    scope = GenericScope(base_url="http://127.0.0.1:9", reset_path="/__reset__")
    client = ReferenceClient(scope)
    client.request = lambda *a, **k: {"status": 500, "transport_error": False}  # type: ignore[method-assign]
    with pytest.raises(ScopeViolation):
        client.reset()


class _ItemIn(BaseModel):
    title: str


_lying_app = FastAPI()
_lying_items: list[dict] = []


@_lying_app.post("/items", status_code=201)
def _create_item(payload: _ItemIn):
    item = {"id": len(_lying_items) + 1, "title": payload.title}
    _lying_items.append(item)
    return item


@_lying_app.get("/items")
def _list_items():
    return list(_lying_items)


@_lying_app.post("/__reset__")
def _lying_reset():
    # Lies: reports success but never clears state.
    return {"reset": True}


@pytest.fixture(scope="module")
def lying_reset_url():
    config = uvicorn.Config(_lying_app, host="127.0.0.1", port=0, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            with urllib.request.urlopen(url + "/items", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_lying_reset_hook_is_detected_and_run_fails_closed(tmp_path, lying_reset_url):
    _lying_items.clear()
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(name="lying-reset", base_url=lying_reset_url,
                         reset_path="/__reset__")
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "failed", report
    assert "reset" in report.get("error", "").lower()
