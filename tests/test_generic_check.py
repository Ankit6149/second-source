"""Regression check: replay an investigation's held-out cases against
the live reference and the stored candidate, and flag any drop from
the baseline score recorded at investigation time."""
from __future__ import annotations

import copy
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


def test_check_matches_baseline_then_detects_regression(tmp_path, demo_url):
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(name="check-notes", base_url=demo_url,
                         reset_path="/__reset__")
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    baseline = report["verification"]

    clean = service.check(created["id"])
    assert clean["verdict"] == "match_on_measured_cases", clean
    assert clean["passed"] == baseline["passed"]
    assert clean["regression"] is False

    spec = service.get_spec(created["id"])
    tampered = copy.deepcopy(spec)
    tampered["collections"]["/notes"]["statuses"]["create"] = 200
    service._save(created["id"], "spec.json", tampered)

    dirty = service.check(created["id"])
    assert dirty["regression"] is True, dirty
    assert dirty["failed"] > 0, dirty
