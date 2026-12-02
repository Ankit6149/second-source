"""Session drivers: how authenticated state reaches target requests.

Trust boundary: secret values (passwords, bearer tokens, cookie values)
live only inside the driver, in memory, for one run. The engine, spec,
reports, observations, and any model prompt see env-var names and
redacted header metadata only. The driver injects credentials at send
time through ``apply`` and learns session state through ``capture``.

Supported today (L0+L1):
- static header from an env var, re-read on every request;
- scripted JSON login recipe (username/password env names) capturing a
  bearer token and/or session cookies from the login response.
Interactive browser capture (L2) and OAuth/OIDC (L3) plug into the same
driver contract later; MFA/CAPTCHA is always performed by the user,
never bypassed.
"""
from __future__ import annotations

from typing import Any, Callable

from .scope import GenericScope, ScopeViolation
from .vault import Vault, VaultError

RequestFn = Callable[..., dict[str, Any]]


def _extract_token(body: Any, field: str) -> str | None:
    current: Any = body
    for part in field.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, str) and current else None


class ScopeSessionDriver:
    """One persona's session state for a single investigation run."""

    def __init__(self, scope: GenericScope, vault: Vault | None = None):
        self.scope = scope
        self._vault = vault or Vault()
        self._cookies: dict[str, str] = {}
        self._token: str | None = None
        self._extra_headers: dict[str, str] = {}
        self._logged_in = False
        # Optional service hook: receives {user_code, verification_url,
        # expires_in} during a device grant (never the device_code).
        self.device_code_handler = None

    # -- state ---------------------------------------------------------
    def health(self) -> str:
        if self._logged_in or not self.scope.login_path:
            return "valid"
        return "needs_human"

    # -- request side ----------------------------------------------------
    def apply(self, headers: dict[str, str]) -> dict[str, str]:
        out = dict(headers)
        out.update(self.scope.auth_headers())
        out.update(self._extra_headers)
        if self._token:
            prefix = self.scope.login_token_prefix
            value = self._token
            if prefix and not value.startswith(prefix):
                value = prefix + value
            out[self.scope.login_token_header] = value
        if self._cookies:
            cookie = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
            out["Cookie"] = f"{out['Cookie']}; {cookie}" if "Cookie" in out else cookie
        return out

    # -- response side ---------------------------------------------------
    def capture(self, header_items: list[tuple[str, str]], body: Any) -> None:
        for name, value in header_items:
            if name.lower() != "set-cookie":
                continue
            first = value.split(";", 1)[0].strip()
            if "=" in first:
                key, val = first.split("=", 1)
                key = key.strip()
                if key:
                    self._cookies[key] = val.strip().strip('"')
        if self.scope.login_path:
            token = _extract_token(body, self.scope.login_token_field)
            if token:
                self._token = token

    def expire(self) -> None:
        """Drop all captured session state so ensure() re-authenticates."""
        self._cookies = {}
        self._token = None
        self._extra_headers = {}
        self._logged_in = False

    # -- login -----------------------------------------------------------
    def ensure(self, request_fn: RequestFn) -> None:
        """Establish the session once, before authenticated probing.

        A captured browser session (``session_ref``) loads from the
        local vault; otherwise the scripted login recipe runs.
        """
        if self._logged_in:
            return
        if self.scope.session_ref:
            try:
                payload = self._vault.get(self.scope.session_ref)
            except VaultError as err:
                raise ScopeViolation(
                    f"captured session {self.scope.session_ref!r} is "
                    "unavailable; run `second-source capture-session` "
                    "first") from err
            cookies = payload.get("cookies") or {}
            if isinstance(cookies, dict):
                self._cookies.update(
                    {str(k): str(v) for k, v in cookies.items()})
            token = payload.get("token")
            if isinstance(token, str) and token:
                self._token = token
            extra = payload.get("headers") or {}
            if isinstance(extra, dict):
                self._extra_headers.update(
                    {str(k): str(v) for k, v in extra.items()})
            if not self._cookies and not self._token \
                    and not self._extra_headers:
                raise ScopeViolation(
                    f"captured session {self.scope.session_ref!r} "
                    "contains no cookies, token, or headers")
            self._logged_in = True
            return
        if not self.scope.login_path:
            self._logged_in = True
            return
        grant = self.scope.login_grant
        if grant == "client_credentials":
            client_id, secret = self.scope.oauth_client()
            form = {"grant_type": "client_credentials",
                    "client_id": client_id}
            if secret:
                form["client_secret"] = secret
            if self.scope.oauth_scope:
                form["scope"] = self.scope.oauth_scope
            self._token_grant(request_fn, form, "client_credentials")
            return
        if grant == "refresh_token":
            client_id, secret = self.scope.oauth_client()
            form = {"grant_type": "refresh_token",
                    "refresh_token": self.scope.oauth_refresh_token(),
                    "client_id": client_id}
            if secret:
                form["client_secret"] = secret
            self._token_grant(request_fn, form, "refresh_token")
            return
        if grant == "device":
            self._device_grant(request_fn)
            return
        credentials = self.scope.login_credentials()
        if credentials is None:  # login_path set implies fail-closed above
            raise ScopeViolation("login recipe is incomplete")
        username, password = credentials
        payload = {
            self.scope.login_username_field: username,
            self.scope.login_password_field: password,
        }
        result = request_fn("POST", self.scope.login_path, payload)
        if result.get("transport_error") or not (200 <= result["status"] < 300):
            raise ScopeViolation(
                f"login failed (status {result['status']}); refusing to "
                "probe an authenticated target without a session")
        if not self._token and not self._cookies \
                and not self.scope.auth_header_env:
            raise ScopeViolation(
                "login response yielded no token or cookie; cannot "
                "establish an authenticated session")
        self._logged_in = True

    def _token_grant(self, request_fn: RequestFn, form: dict[str, str],
                     label: str) -> None:
        result = request_fn("POST", self.scope.login_path, None, form=form)
        if result.get("transport_error") \
                or not (200 <= result["status"] < 300):
            raise ScopeViolation(
                f"{label} grant failed (status {result['status']}); "
                "refusing to probe without a session")
        if not self._token and not self._cookies:
            raise ScopeViolation(
                f"{label} grant response yielded no token or cookie")
        self._logged_in = True

    def _device_grant(self, request_fn: RequestFn) -> None:
        """OAuth device authorization grant (RFC 8628 shape).

        The user authorizes on the provider's page using the displayed
        user code (surfaced through ``device_code_handler``); this
        driver only polls. Denials/expiry fail closed.
        """
        import time as _time

        if not self.scope.device_authorization_path:
            raise ScopeViolation(
                "device grant requires device_authorization_path")
        client_id, secret = self.scope.oauth_client()
        form: dict[str, str] = {"client_id": client_id}
        if self.scope.oauth_scope:
            form["scope"] = self.scope.oauth_scope
        result = request_fn("POST", self.scope.device_authorization_path,
                            None, form=form)
        body = result.get("body") or {}
        if result.get("transport_error") \
                or not (200 <= result["status"] < 300) \
                or not isinstance(body, dict) or not body.get("device_code"):
            raise ScopeViolation(
                f"device authorization failed (status {result['status']})")
        device_code = str(body["device_code"])
        info = {
            "user_code": str(body.get("user_code", "")),
            "verification_url": str(
                body.get("verification_uri")
                or body.get("verification_url") or ""),
            "expires_in": body.get("expires_in"),
        }
        if self.device_code_handler is not None:
            self.device_code_handler(info)
        try:
            interval = float(body.get("interval", 5) or 5)
        except (TypeError, ValueError):
            interval = 5.0
        try:
            expires = float(body.get("expires_in", 300) or 300)
        except (TypeError, ValueError):
            expires = 300.0
        deadline = _time.time() + min(expires, 900.0)
        while _time.time() < deadline:
            _time.sleep(max(interval, 0.05))
            poll_form = {
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": device_code,
                "client_id": client_id,
            }
            if secret:
                poll_form["client_secret"] = secret
            polled = request_fn("POST", self.scope.login_path, None,
                                form=poll_form)
            if 200 <= polled["status"] < 300 and self._token:
                self._logged_in = True
                return
            error = ""
            if isinstance(polled.get("body"), dict):
                error = str(polled["body"].get("error", ""))
            if error == "authorization_pending":
                continue
            if error == "slow_down":
                interval += 1.0
                continue
            raise ScopeViolation(
                f"device grant failed ({error or polled['status']})")
        raise ScopeViolation("device grant expired before authorization")


def build_session_driver(scope: GenericScope,
                         vault: Vault | None = None) -> ScopeSessionDriver:
    return ScopeSessionDriver(scope, vault=vault)
