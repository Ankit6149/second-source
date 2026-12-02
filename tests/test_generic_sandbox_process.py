"""Stage-1 process target lifecycle: start an operator-trusted local
command, wait for readiness, expose its loopback base URL, and always
stop it. This is lifecycle management for the operator's own code —
not isolation for untrusted code (that is the container tier).
"""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import pytest

import second_source.cli as cli
from second_source.generic import sandbox as sandbox_module
from second_source.generic.sandbox import (
    ContainerSandbox,
    ContainerTargetConfig,
    ProcessSandbox,
    ProcessTargetConfig,
    SandboxError,
    SandboxUnavailable,
    require_container_engine,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_process_sandbox_starts_demo_api_and_stops_it():
    config = ProcessTargetConfig(
        argv=[sys.executable, "-m", "uvicorn", "second_source.demo_api:app",
              "--host", "127.0.0.1", "--port", "{port}"],
        cwd=REPO_ROOT, health_path="/health", ready_timeout_s=20)
    with ProcessSandbox(config) as sandbox:
        assert sandbox.base_url.startswith("http://127.0.0.1:")
        with urllib.request.urlopen(sandbox.base_url + "/health",
                                    timeout=5) as resp:
            assert resp.status == 200
        receipt = sandbox.receipt()
        assert receipt["backend"] == "process-stage1"
        assert receipt["isolation"] == "trusted-operator-command-only"
    assert sandbox._proc.poll() is not None


def test_process_sandbox_early_exit_fails_with_log_tail():
    config = ProcessTargetConfig(
        argv=[sys.executable, "-c", "raise SystemExit(3)"],
        cwd=REPO_ROOT, health_path="/health", ready_timeout_s=10)
    with pytest.raises(SandboxError):
        with ProcessSandbox(config):
            pass


def test_process_sandbox_env_is_allowlisted(monkeypatch):
    monkeypatch.setenv("SS_ALLOWED", "yes")
    monkeypatch.setenv("SS_NOT_ALLOWED", "no")
    config = ProcessTargetConfig(
        argv=[sys.executable, "-c", "pass"],
        env_allowlist=("SS_ALLOWED",))
    env = ProcessSandbox(config)._build_env(12345)
    assert env["SS_ALLOWED"] == "yes"
    assert "SS_NOT_ALLOWED" not in env
    assert env["PORT"] == "12345"


def test_cli_investigate_can_start_sandbox_target(monkeypatch):
    captured = {}
    state = {"stopped": False}

    class FakeSandbox:
        def __init__(self, config):
            captured["config"] = config
            self.base_url = "http://127.0.0.1:49152"

        def start(self):
            pass

        def stop(self):
            state["stopped"] = True

        def receipt(self):
            return {"backend": "process-stage1"}

    class FakeService:
        def create(self, scope):
            captured["scope"] = scope
            return {"id": "inv-sandbox-cli"}

        def run(self, inv_id, **kwargs):
            return {"id": inv_id, "state": "failed", "error": "stop"}

    monkeypatch.setattr(cli, "ProcessSandbox", FakeSandbox)
    monkeypatch.setattr(cli, "InvestigationService", lambda: FakeService())
    args = cli.build_parser().parse_args([
        "investigate",
        "--sandbox-command", '["python", "-m", "app", "--port", "{port}"]',
        "--sandbox-env", "SS_ALLOWED",
    ])
    assert cli.cmd_investigate(args) == 1
    assert captured["scope"].base_url == "http://127.0.0.1:49152"
    assert captured["config"].argv[0] == "python"
    assert captured["config"].env_allowlist == ("SS_ALLOWED",)
    assert state["stopped"] is True


_PINNED = "example/app@sha256:" + "a" * 64


class _FakeRunner:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, argv):
        self.calls.append(list(argv))

        class _Result:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _Result()


def test_container_sandbox_hardened_lifecycle_with_fake_engine():
    runner = _FakeRunner()
    sandbox = ContainerSandbox(
        ContainerTargetConfig(image=_PINNED, internal_port=9000),
        runner=runner, engine="docker")
    sandbox._wait_ready = lambda: None  # type: ignore[method-assign]
    sandbox.start()
    try:
        assert sandbox.base_url.startswith("http://127.0.0.1:")
        network_argv, run_argv = runner.calls[0], runner.calls[1]
        assert "--internal" in network_argv
        for flag in ("--read-only", "--cap-drop", "ALL",
                     "--security-opt", "no-new-privileges",
                     "--user", "65534:65534", "--memory", "--cpus",
                     "--pids-limit"):
            assert flag in run_argv, run_argv
        publish = run_argv[run_argv.index("-p") + 1]
        assert publish.startswith("127.0.0.1:") and publish.endswith(":9000")
        assert run_argv[-1] == _PINNED
        assert sandbox.receipt()["backend"] == "container-stage2"
    finally:
        sandbox.stop()
    flat = [" ".join(call) for call in runner.calls]
    assert any(" rm -f " in f" {c} " for c in flat)
    assert any("network rm" in c for c in flat)


def test_container_sandbox_rejects_unpinned_image():
    with pytest.raises(SandboxError):
        ContainerSandbox(ContainerTargetConfig(image="example/app:latest"),
                         runner=_FakeRunner(), engine="docker")


def test_container_tier_fails_closed_without_engine(monkeypatch):
    monkeypatch.setattr(sandbox_module.shutil, "which", lambda _name: None)
    with pytest.raises(SandboxUnavailable):
        require_container_engine()
    sandbox = ContainerSandbox(ContainerTargetConfig(image=_PINNED),
                               runner=_FakeRunner())
    with pytest.raises(SandboxUnavailable):
        sandbox.start()
