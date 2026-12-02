"""Interactive session controls: pause/resume, cancel, mutation
approval gates, and the per-investigation event timeline.

These are the engine primitives the Reconstruction Lab drives: a run
must be stoppable, pausable, and (in approve mode) unable to mutate
the target without an explicit human approval per step.
"""
from __future__ import annotations

import threading
import time
import urllib.request

import pytest
import uvicorn

from second_source.demo_api import app as demo_app
from second_source.generic.scope import GenericScope
from second_source.generic.service import InvestigationService


@pytest.fixture(scope="module")
def demo_url():
    config = uvicorn.Config(demo_app, host="127.0.0.1", port=0, log_level="error")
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
            with urllib.request.urlopen(url + "/health", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def _make(tmp_path, demo_url, **scope_kwargs):
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(name="interactive-notes", base_url=demo_url,
                         reset_path="/__reset__", **scope_kwargs)
    created = service.create(scope)
    return service, created["id"]


def _wait_state(service, inv_id, wanted, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = service.get(inv_id)["state"]
        if state == wanted:
            return True
        if state in ("failed", "cancelled", "completed") and wanted != state:
            return False
        time.sleep(0.05)
    return False


def test_pause_then_resume_completes(tmp_path, demo_url):
    service, inv_id = _make(tmp_path, demo_url)
    service.set_control(inv_id, "pause")
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(service.run(inv_id)), daemon=True)
    thread.start()
    assert _wait_state(service, inv_id, "paused"), service.get(inv_id)
    service.set_control(inv_id, "resume")
    thread.join(timeout=60)
    assert not thread.is_alive()
    assert result["state"] == "completed", result
    assert result["verification"]["failed"] == 0
    events = service.list_events(inv_id)
    kinds = [e["kind"] for e in events]
    assert "step_observed" in kinds
    observed = [e for e in events if e["kind"] == "step_observed"]
    assert observed and "body" not in observed[0]


def test_cancel_while_paused_stops_run(tmp_path, demo_url):
    service, inv_id = _make(tmp_path, demo_url)
    service.set_control(inv_id, "pause")
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(service.run(inv_id)), daemon=True)
    thread.start()
    assert _wait_state(service, inv_id, "paused"), service.get(inv_id)
    service.set_control(inv_id, "cancel")
    thread.join(timeout=30)
    assert not thread.is_alive()
    assert result["state"] == "cancelled", result


def test_mutations_require_approval_when_enabled(tmp_path, demo_url):
    service, inv_id = _make(
        tmp_path, demo_url, require_approval_for_mutations=True)
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(service.run(inv_id)), daemon=True)
    thread.start()
    saw_waiting = False
    deadline = time.time() + 90
    while thread.is_alive() and time.time() < deadline:
        report = service.get(inv_id)
        if report["state"] == "waiting_for_approval":
            saw_waiting = True
            pending = report.get("pending_step") or {}
            assert pending.get("method") not in (None, "GET"), pending
            service.set_control(inv_id, "approve", step=pending.get("name"))
        time.sleep(0.05)
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert saw_waiting, "run never waited for approval"
    assert result["state"] == "completed", result
    assert result["verification"]["failed"] == 0, result.get("verification")


def test_http_control_and_events_endpoints(tmp_path, demo_url):
    from fastapi.testclient import TestClient

    from second_source.generic.http_api import create_app

    service = InvestigationService(tmp_path / "runs")
    client = TestClient(create_app(service))
    created = client.post("/engine/v1/investigations", json={
        "base_url": demo_url, "reset_path": "/__reset__",
        "run_immediately": False})
    assert created.status_code == 202, created.text
    inv_id = created.json()["id"]
    paused = client.post(f"/engine/v1/investigations/{inv_id}/control",
                         json={"command": "pause"})
    assert paused.status_code == 200, paused.text
    assert paused.json()["control"]["command"] == "pause"
    events = client.get(f"/engine/v1/investigations/{inv_id}/events")
    assert events.status_code == 200
    assert isinstance(events.json()["events"], list)
    bad = client.post(f"/engine/v1/investigations/{inv_id}/control",
                      json={"command": "explode"})
    assert bad.status_code == 400


def test_approve_all_releases_remaining_mutations(tmp_path, demo_url):
    service, inv_id = _make(
        tmp_path, demo_url, require_approval_for_mutations=True)
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(service.run(inv_id)), daemon=True)
    thread.start()
    assert _wait_state(service, inv_id, "waiting_for_approval"), \
        service.get(inv_id)
    service.set_control(inv_id, "approve_all")
    thread.join(timeout=90)
    assert not thread.is_alive()
    assert result["state"] == "completed", result
    assert result["verification"]["failed"] == 0, result.get("verification")


def test_mcp_control_and_events_tools(tmp_path, demo_url):
    pytest.importorskip("mcp")
    import asyncio

    from mcp import Client

    from second_source.mcp_server import create_server

    service, inv_id = _make(tmp_path, demo_url)

    async def exercise():
        async with Client(create_server(service)) as client:
            tools = await client.list_tools()
            names = [tool.name for tool in tools.tools]
            controlled = await client.call_tool(
                "second_source_control_investigation",
                {"investigation_id": inv_id, "command": "pause"})
            events = await client.call_tool(
                "second_source_list_events",
                {"investigation_id": inv_id})
            return names, controlled.structured_content, \
                events.structured_content

    names, controlled, events = asyncio.run(exercise())
    assert "second_source_control_investigation" in names
    assert "second_source_list_events" in names
    assert controlled["control"]["command"] == "pause"
    assert any(e["kind"] == "control" for e in events["events"])
