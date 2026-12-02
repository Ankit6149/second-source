"""Target lifecycle management for investigations.

Stage 1 (this module): run the operator's own local command as a
managed child process — start, readiness wait, loopback base URL,
guaranteed stop. This is lifecycle automation for *trusted* operator
code on their own machine. It is explicitly **not** a security
sandbox for untrusted code; that is the hardened-container tier,
which must fail closed when no container engine is available rather
than silently downgrading to a host process.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_BASE_ENV_KEYS = ("PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP",
                  "HOME", "USERPROFILE", "LANG", "LC_ALL")


class SandboxError(RuntimeError):
    """Raised when a managed target cannot start or become ready."""


class SandboxUnavailable(SandboxError):
    """Raised when a requested isolation tier is not available."""


def detect_container_engine() -> str | None:
    """Return 'docker'/'podman' if a container CLI is on PATH, else None."""
    for name in ("docker", "podman"):
        if shutil.which(name):
            return name
    return None


def require_container_engine() -> str:
    engine = detect_container_engine()
    if engine is None:
        raise SandboxUnavailable(
            "no container engine (docker/podman) found on PATH; the "
            "hardened-container sandbox tier is unavailable and will not "
            "downgrade to a host process for untrusted code")
    return engine


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@dataclass
class ProcessTargetConfig:
    """Operator-supplied command that serves the target on loopback.

    The literal token ``{port}`` inside any argv element is replaced
    with the chosen free port; the port is also exported through
    ``port_env``. Only allowlisted environment variables (plus a small
    platform base set) are passed to the child.
    """

    argv: list[str]
    cwd: Path | None = None
    port_env: str = "PORT"
    health_path: str = "/health"
    ready_timeout_s: float = 30.0
    env_allowlist: tuple[str, ...] = field(default_factory=tuple)


class ProcessSandbox:
    """Lifecycle: start → wait-ready → (investigate) → stop → receipt."""

    def __init__(self, config: ProcessTargetConfig):
        if not config.argv:
            raise SandboxError("sandbox command argv must not be empty")
        self.config = config
        self._proc: subprocess.Popen | None = None
        self._port: int | None = None
        self._log = None
        self._log_path: Path | None = None

    @property
    def base_url(self) -> str:
        if self._port is None:
            raise SandboxError("sandbox not started")
        return f"http://127.0.0.1:{self._port}"

    def _build_env(self, port: int) -> dict[str, str]:
        env = {k: v for k in _BASE_ENV_KEYS
               if (v := os.environ.get(k)) is not None}
        for name in self.config.env_allowlist:
            if name in os.environ:
                env[name] = os.environ[name]
        env[self.config.port_env] = str(port)
        return env

    def _log_tail(self, lines: int = 20) -> str:
        if not self._log_path or not self._log_path.exists():
            return ""
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return "\n".join(text.strip().splitlines()[-lines:])

    def __enter__(self) -> "ProcessSandbox":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    def start(self) -> None:
        if self._proc is not None:
            raise SandboxError("sandbox already started")
        port = _free_port()
        argv = [part.replace("{port}", str(port)) for part in self.config.argv]
        fd, log_name = tempfile.mkstemp(prefix="second-source-sandbox-",
                                        suffix=".log")
        self._log_path = Path(log_name)
        self._log = os.fdopen(fd, "wb")
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        try:
            self._proc = subprocess.Popen(
                argv, cwd=str(self.config.cwd) if self.config.cwd else None,
                env=self._build_env(port), stdout=self._log,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                **kwargs)
        except OSError as err:
            self.stop()
            raise SandboxError(f"failed to start sandbox command: {err}") from err
        self._port = port
        try:
            self._wait_ready()
        except SandboxError:
            self.stop()
            raise

    def _wait_ready(self) -> None:
        assert self._proc is not None
        url = self.base_url + "/" + self.config.health_path.lstrip("/")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.time() + self.config.ready_timeout_s
        while time.time() < deadline:
            if self._proc.poll() is not None:
                raise SandboxError(
                    f"sandbox command exited early with code "
                    f"{self._proc.returncode}; log tail:\n{self._log_tail()}")
            try:
                with opener.open(url, timeout=2) as resp:
                    if 200 <= resp.status < 500:
                        return
            except urllib.error.HTTPError as err:
                if err.code < 500:
                    return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.1)
        raise SandboxError(
            f"sandbox target did not become ready at {url} within "
            f"{self.config.ready_timeout_s}s; log tail:\n{self._log_tail()}")

    def stop(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=10)
                else:
                    self._proc.terminate()
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        if self._log is not None:
            try:
                self._log.close()
            except OSError:
                pass
            self._log = None

    def receipt(self) -> dict[str, Any]:
        return {
            "backend": "process-stage1",
            "isolation": "trusted-operator-command-only",
            "argv0": self.config.argv[0] if self.config.argv else None,
            "port": self._port,
            "pid": self._proc.pid if self._proc else None,
            "log_path": str(self._log_path) if self._log_path else None,
        }


_DIGEST_RE = re.compile(r"@sha256:[0-9a-fA-F]{64}$")


@dataclass
class ContainerTargetConfig:
    """Hardened container target (Stage 2).

    The image must be digest-pinned; the container runs non-root,
    read-only, capability-free, resource-limited, on an internal
    network with only a loopback-published port. Arbitrary-code
    targets belong here (or stronger), never in the Stage-1 host
    process tier.
    """

    image: str
    internal_port: int = 8000
    command: list[str] | None = None
    health_path: str = "/health"
    ready_timeout_s: float = 60.0
    env_allowlist: tuple[str, ...] = field(default_factory=tuple)
    memory: str = "512m"
    cpus: str = "1"
    pids_limit: int = 256

    def validate(self) -> None:
        if not _DIGEST_RE.search(self.image or ""):
            raise SandboxError(
                "container image must be digest-pinned "
                "(name@sha256:<64 hex>); mutable tags are refused")
        if self.command is not None and (
                not isinstance(self.command, list)
                or not all(isinstance(p, str) for p in self.command)):
            raise SandboxError("container command must be an argv list")


def _default_runner(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=120)


class ContainerSandbox:
    """Stage-2 lifecycle over a container engine CLI (docker/podman).

    Fails closed with SandboxUnavailable when no engine exists —
    there is no silent downgrade to a host process.
    """

    def __init__(self, config: ContainerTargetConfig, runner=None,
                 engine: str | None = None):
        config.validate()
        self.config = config
        self._runner = runner or _default_runner
        self._engine = engine
        suffix = os.urandom(4).hex()
        self._name = f"ss-target-{suffix}"
        self._network = f"ss-net-{suffix}"
        self._host_port: int | None = None
        self._started = False

    @property
    def base_url(self) -> str:
        if self._host_port is None:
            raise SandboxError("container sandbox not started")
        return f"http://127.0.0.1:{self._host_port}"

    def _engine_name(self) -> str:
        return self._engine or require_container_engine()

    def build_network_argv(self) -> list[str]:
        return [self._engine_name(), "network", "create", "--internal",
                self._network]

    def build_run_argv(self) -> list[str]:
        cfg = self.config
        argv = [
            self._engine_name(), "run", "-d",
            "--name", self._name,
            "--network", self._network,
            "-p", f"127.0.0.1:{self._host_port}:{cfg.internal_port}",
            "--read-only",
            "--tmpfs", "/tmp",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--user", "65534:65534",
            "--memory", cfg.memory,
            "--cpus", cfg.cpus,
            "--pids-limit", str(cfg.pids_limit),
            "-e", f"PORT={cfg.internal_port}",
        ]
        for name in cfg.env_allowlist:
            if name in os.environ:
                argv += ["-e", f"{name}={os.environ[name]}"]
        argv.append(cfg.image)
        argv += list(cfg.command or [])
        return argv

    def _run_checked(self, argv: list[str], what: str) -> None:
        result = self._runner(argv)
        if getattr(result, "returncode", 1) != 0:
            tail = (getattr(result, "stderr", "") or "")[-300:]
            raise SandboxError(f"container {what} failed: {tail.strip()}")

    def __enter__(self) -> "ContainerSandbox":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    def start(self) -> None:
        if self._started:
            raise SandboxError("container sandbox already started")
        self._host_port = _free_port()
        try:
            self._run_checked(self.build_network_argv(), "network create")
            self._run_checked(self.build_run_argv(), "run")
            self._started = True
            self._wait_ready()
        except Exception:
            self.stop()
            raise

    def _wait_ready(self) -> None:
        url = self.base_url + "/" + self.config.health_path.lstrip("/")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.time() + self.config.ready_timeout_s
        while time.time() < deadline:
            try:
                with opener.open(url, timeout=2) as resp:
                    if 200 <= resp.status < 500:
                        return
            except urllib.error.HTTPError as err:
                if err.code < 500:
                    return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.2)
        raise SandboxError(
            f"container target did not become ready at {url} within "
            f"{self.config.ready_timeout_s}s")

    def stop(self) -> None:
        engine = self._engine or detect_container_engine()
        if engine is None:
            return
        for argv in ([engine, "rm", "-f", self._name],
                     [engine, "network", "rm", self._network]):
            try:
                self._runner(argv)
            except Exception:
                pass
        self._started = False

    def receipt(self) -> dict[str, Any]:
        return {
            "backend": "container-stage2",
            "isolation": "hardened-container-internal-network",
            "engine": self._engine or detect_container_engine(),
            "image": self.config.image,
            "name": self._name,
            "network": self._network,
            "port": self._host_port,
        }
