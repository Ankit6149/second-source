"""L2 browser sign-in capture + local session vault.

The user signs in personally in a real browser (MFA/CAPTCHA included);
Second Source stores only the resulting session cookies/token in an
OS-protected local vault and later investigations reference it by name
(`session_ref`). Secret values must never appear in vault files in
plaintext on Windows (DPAPI) or in any run artifact.
"""
from __future__ import annotations

import threading
import time
import urllib.request

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from second_source.generic.browser_capture import capture_session
from second_source.generic.scope import GenericScope
from second_source.generic.session import build_session_driver
from second_source.generic.vault import Vault

COOKIE_SECRET = "cookie-secret-value"
TOKEN_SECRET = "tok-secret-value"


def test_vault_roundtrip_without_plaintext_secrets(tmp_path):
    vault = Vault(tmp_path / "vault")
    payload = {"cookies": {"session": COOKIE_SECRET}, "token": TOKEN_SECRET}
    vault.put("myapp", payload)
    assert vault.get("myapp") == payload
    raw = b"".join(p.read_bytes() for p in (tmp_path / "vault").rglob("*")
                   if p.is_file())
    assert COOKIE_SECRET.encode() not in raw
    assert TOKEN_SECRET.encode() not in raw
    assert vault.list_refs() == ["myapp"]
    vault.delete("myapp")
    assert vault.list_refs() == []


def test_driver_loads_captured_session_from_vault(tmp_path):
    vault = Vault(tmp_path / "vault")
    vault.put("myapp", {"cookies": {"session": COOKIE_SECRET},
                        "token": TOKEN_SECRET})
    scope = GenericScope(base_url="http://127.0.0.1:8000",
                         session_ref="myapp")
    driver = build_session_driver(scope, vault=vault)

    def _must_not_call(*a, **k):  # captured sessions need no login request
        raise AssertionError("login request should not be made")

    driver.ensure(_must_not_call)
    headers = driver.apply({})
    assert headers["Cookie"] == f"session={COOKIE_SECRET}"
    assert headers["Authorization"] == f"Bearer {TOKEN_SECRET}"


_web_app = FastAPI()

_LOGIN_HTML = """<!doctype html><html><body>
<form method="post" action="/login">
<input name="username"><input name="password" type="password">
<button type="submit">Sign in</button></form></body></html>"""


@_web_app.get("/login-page", response_class=HTMLResponse)
def _login_page():
    return _LOGIN_HTML


@_web_app.post("/login")
async def _web_login(request: Request):
    form = await request.form()
    if form.get("username") == "alice" and form.get("password") == "pw-alice":
        resp = RedirectResponse("/app", status_code=303)
        resp.set_cookie("session", COOKIE_SECRET, httponly=True)
        return resp
    return HTMLResponse("bad credentials", status_code=401)


@_web_app.get("/app", response_class=HTMLResponse)
def _app_page(request: Request):
    if request.cookies.get("session") == COOKIE_SECRET:
        return "<html><body>signed in</body></html>"
    return HTMLResponse("unauthorized", status_code=401)


@pytest.fixture(scope="module")
def web_url():
    config = uvicorn.Config(_web_app, host="127.0.0.1", port=0, log_level="error")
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
            with urllib.request.urlopen(url + "/login-page", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_browser_capture_stores_session_cookie(tmp_path, web_url):
    pytest.importorskip("playwright")
    vault = Vault(tmp_path / "vault")

    def _sign_in(page):
        page.fill('input[name="username"]', "alice")
        page.fill('input[name="password"]', "pw-alice")
        page.click('button[type="submit"]')
        page.wait_for_url("**/app")

    receipt = capture_session(
        web_url + "/login-page", "myapp", vault=vault,
        headless=True, channel="msedge", interact=_sign_in)
    assert "session" in receipt["cookie_names"]
    stored = vault.get("myapp")
    assert stored["cookies"]["session"] == COOKIE_SECRET
    raw = b"".join(p.read_bytes() for p in (tmp_path / "vault").rglob("*")
                   if p.is_file())
    assert COOKIE_SECRET.encode() not in raw
