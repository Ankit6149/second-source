"""Authorization scope for generic HTTP reconstruction targets.

Fail-closed rules:
- Loopback hosts only, unless the operator explicitly opts into a remote
  target AND records an authorization statement (kept in every report).
- Cloud metadata endpoints are always refused.
- Only allowlisted methods and path patterns may be probed.
- Auth is referenced by environment-variable NAME; secret values never
  enter specs, observations, or reports.
"""
from __future__ import annotations

import ipaddress
import os
import socket
from fnmatch import fnmatchcase
from urllib.parse import urlsplit

from pydantic import Field, field_validator

from ..contracts import StrictModel

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal"}
BLOCKED_IPS = {"169.254.169.254", "fd00:ec2::254"}
KNOWN_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Provider credentials must never be usable as a target auth header: a
# caller who can name the env var could exfiltrate the operator's keys
# to a server it controls (security review HIGH-2).
PROVIDER_KEY_ENVS = {
    "MODEL_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
    "META_API_KEY", "GEMMA_API_KEY",
}
DISCOVERY_PATH = "/openapi.json"


class ScopeViolation(RuntimeError):
    """Raised before any out-of-scope request is sent."""


def match_path(path: str, patterns: tuple[str, ...]) -> bool:
    """Anchored patterns: exact, `/foo/*` (one segment), `/foo/**` (deep)."""
    for pattern in patterns:
        if pattern.endswith("/**") and (
            path == pattern[:-3] or path.startswith(pattern[:-2])
        ):
            return True
        if pattern.endswith("/*") and not pattern.endswith("/**"):
            parent = pattern[:-2]
            if path.startswith(parent + "/") and "/" not in path[len(parent) + 1:]:
                return True
        if "*" not in pattern and path == pattern:
            return True
        if "*" in pattern and not pattern.endswith(("/*", "/**")):
            ps, xs = pattern.split("/"), path.split("/")
            if len(ps) == len(xs) and all(
                fnmatchcase(x, p) for x, p in zip(xs, ps)
            ):
                return True
    return False


class GenericScope(StrictModel):
    name: str = "custom-api"
    base_url: str
    allowed_paths: tuple[str, ...] = ("/**",)
    allowed_methods: tuple[str, ...] = KNOWN_METHODS
    auth_header_name: str = "Authorization"
    auth_header_env: str | None = None
    reset_path: str | None = None
    allow_remote: bool = False
    authorization: str = ""
    max_requests: int = Field(default=300, ge=1, le=5000)
    timeout_s: float = Field(default=10.0, gt=0, le=120)
    max_body_bytes: int = Field(default=262144, ge=1024, le=4194304)

    @field_validator("base_url")
    @classmethod
    def _clean_base_url(cls, value: str) -> str:
        parts = urlsplit(value.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("base_url must be an http(s) URL with a host")
        if parts.username or parts.password or parts.fragment:
            raise ValueError("base_url must not contain credentials or a fragment")
        if parts.query:
            raise ValueError("base_url must not contain a query string")
        if ".." in parts.path.split("/") or "\\" in parts.path:
            raise ValueError("base_url path must be a plain prefix like /api")
        return value.strip().rstrip("/")

    @field_validator("allowed_methods")
    @classmethod
    def _known_methods(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        upper = tuple(m.upper() for m in value)
        unknown = [m for m in upper if m not in KNOWN_METHODS]
        if unknown:
            raise ValueError(f"unknown HTTP methods: {unknown}")
        return upper

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or ""

    @property
    def is_loopback(self) -> bool:
        host = self.host.lower()
        if host in LOOPBACK_HOSTS:
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def resolved_ips(self) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        """DNS answers for the target host (IP literals resolve to themselves)."""
        host = self.host
        try:
            infos = socket.getaddrinfo(host, None)
        except (socket.gaierror, UnicodeError, ValueError) as err:
            raise ScopeViolation(f"cannot resolve target host {host!r}") from err
        ips = []
        for info in infos:
            try:
                ip = ipaddress.ip_address(info[4][0].split("%")[0])
            except ValueError:
                continue
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            ips.append(ip)
        if not ips:
            raise ScopeViolation(f"cannot resolve target host {host!r}")
        return ips

    def validate_target(self) -> None:
        host = self.host.lower().rstrip(".")
        if host in BLOCKED_HOSTS:
            raise ScopeViolation(f"refused metadata endpoint host: {host}")
        # Classify by resolved addresses, not spelling: integer/hex host
        # forms and DNS names must not smuggle private or metadata IPs in.
        # (Residual TOCTOU/rebinding risk is documented; redirects are
        # separately refused by the client.)
        ips = self.resolved_ips()
        for ip in ips:
            if str(ip) in BLOCKED_IPS:
                raise ScopeViolation(
                    f"refused metadata endpoint address for {host}: {ip}")
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
                raise ScopeViolation(
                    f"refused target address class for {host}: {ip}")
        all_loopback = all(ip.is_loopback for ip in ips)
        if not all_loopback:
            if not self.allow_remote:
                raise ScopeViolation(
                    "non-loopback target refused; set allow_remote only for a "
                    "system you own or are explicitly authorized to test"
                )
            if len(self.authorization.strip()) < 12:
                raise ScopeViolation(
                    "remote target requires an authorization statement "
                    "(recorded in the evidence report)"
                )
            for ip in ips:
                if not ip.is_global and not ip.is_loopback:
                    # Non-global (private, CGNAT, ULA, reserved) targets
                    # are a separate, louder opt-in: authorization must
                    # name that it is a private/internal network.
                    if "private" not in self.authorization.lower() \
                            and "lan" not in self.authorization.lower() \
                            and "internal" not in self.authorization.lower():
                        raise ScopeViolation(
                            "target resolves to a non-global address; the "
                            "authorization statement must explicitly mention "
                            "the private/internal network")

    def check(self, method: str, path: str) -> None:
        method = method.upper()
        if method not in self.allowed_methods:
            raise ScopeViolation(f"method not allowed by scope: {method}")
        # Fail closed on anything that could make scope matching and the
        # target server's routing disagree (encodings, matrix params,
        # query/fragment smuggling). Generated steps never need these.
        if any(ch in path for ch in "%?#;") or not path.isprintable():
            raise ScopeViolation(f"unsafe path encoding: {path!r}")
        clean = "/" + path.strip().lstrip("/")
        if ".." in clean.split("/") or "\\" in clean or "//" in clean:
            raise ScopeViolation(f"unsafe path: {path!r}")
        # Infrastructure exemptions (still bound by loopback/remote rules
        # enforced in validate_target): the discovery document is the
        # target's own public schema, and the operator's reset hook is
        # POST-only.
        if method == "GET" and clean == DISCOVERY_PATH:
            return
        if method == "POST" and self.reset_path and clean == self.reset_path:
            return
        if not match_path(clean, self.allowed_paths):
            raise ScopeViolation(f"path outside allowed scope: {clean}")

    def auth_headers(self) -> dict[str, str]:
        if not self.auth_header_env:
            return {}
        if self.auth_header_env.upper() in PROVIDER_KEY_ENVS:
            raise ScopeViolation(
                f"refusing to send provider credential env var "
                f"{self.auth_header_env} to a target; use a dedicated "
                "target-only env var")
        value = os.environ.get(self.auth_header_env, "")
        if not value:
            raise ScopeViolation(
                f"auth env var {self.auth_header_env} is not set"
            )
        return {self.auth_header_name: value}

    def public_dict(self) -> dict:
        data = self.model_dump()
        data["is_loopback"] = self.is_loopback
        return data
