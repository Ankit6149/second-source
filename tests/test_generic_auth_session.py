"""v0.2 auth/session foundation: per-request env auth, cookie and
token login recipe, and an end-to-end authenticated investigation.

Secrets (password, token, cookie value) must never appear in any
persisted artifact — only environment-variable names may be stored.
"""
from __future__ import annotations

import threading
import time
import urllib.request

import pytest
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import second_source.cli as cli
from second_source.generic.scope import GenericScope, ScopeViolation
from second_source.generic.service import InvestigationService
from second_source.generic.session import build_session_driver

PASSWORD = "pw-alice-secret"
TOKEN = "tok-alice-secret"


def test_env_auth_header_is_read_per_request(monkeypatch):
    monkeypatch.setenv("SS_TEST_AUTH", "Bearer one")
    scope = GenericScope(base_url="http://127.0.0.1:8000",
                         auth_header_env="SS_TEST_AUTH")
    driver = build_session_driver(scope)
    assert driver.apply({})["Authorization"] == "Bearer one"
    monkeypatch.setenv("SS_TEST_AUTH", "Bearer two")
    assert driver.apply({})["Authorization"] == "Bearer two"


def test_cookie_capture_and_replay():
    scope = GenericScope(base_url="http://127.0.0.1:8000", login_path="/login")
    driver = build_session_driver(scope)
    driver.capture([("Set-Cookie", "session=abc123; HttpOnly; Path=/")], {})
    assert driver.apply({})["Cookie"] == "session=abc123"


def test_token_capture_from_login_body():
    scope = GenericScope(base_url="http://127.0.0.1:8000", login_path="/login")
    driver = build_session_driver(scope)
    driver.capture([], {"access_token": "tok-xyz", "token_type": "bearer"})
    assert driver.apply({})["Authorization"] == "Bearer tok-xyz"


def test_login_recipe_without_credential_envs_fails_closed():
    scope = GenericScope(base_url="http://127.0.0.1:8000", login_path="/login")
    driver = build_session_driver(scope)
    with pytest.raises(ScopeViolation):
        driver.ensure(lambda *a, **k: {"status": 200, "body": {}})


class _LoginIn(BaseModel):
    username: str
    password: str


class _ItemIn(BaseModel):
    title: str


class _ItemPatch(BaseModel):
    title: str | None = None


_auth_app = FastAPI()
_items: list[dict] = []
_counter = {"next": 1}


_USERS = {"alice": (PASSWORD, TOKEN), "bob": ("pw-bob-secret", "tok-bob-secret")}


def _require_auth(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    cookie = request.cookies.get("session", "")
    for user, (_pw, token) in _USERS.items():
        if auth == f"Bearer {token}" or cookie == token:
            return user
    raise HTTPException(status_code=401, detail="unauthorized")


def _public(item: dict) -> dict:
    return {"id": item["id"], "title": item["title"]}


@_auth_app.post("/login")
def _login(payload: _LoginIn):
    record = _USERS.get(payload.username)
    if record is None or payload.password != record[0]:
        raise HTTPException(status_code=401, detail="bad credentials")
    resp = JSONResponse({"access_token": record[1], "token_type": "bearer"})
    resp.set_cookie("session", record[1], httponly=True)
    return resp


@_auth_app.post("/items", status_code=201)
def _create(payload: _ItemIn, request: Request):
    user = _require_auth(request)
    item = {"id": _counter["next"], "title": payload.title, "owner": user}
    _counter["next"] += 1
    _items.append(item)
    return _public(item)


@_auth_app.get("/items")
def _list(request: Request):
    user = _require_auth(request)
    return [_public(i) for i in _items if i["owner"] == user]


@_auth_app.get("/items/{item_id}")
def _get(item_id: int, request: Request):
    user = _require_auth(request)
    for item in _items:
        if item["id"] == item_id and item["owner"] == user:
            return _public(item)
    raise HTTPException(status_code=404, detail="not found")


@_auth_app.patch("/items/{item_id}")
def _patch(item_id: int, payload: _ItemPatch, request: Request):
    user = _require_auth(request)
    for item in _items:
        if item["id"] == item_id and item["owner"] == user:
            if payload.title is not None:
                item["title"] = payload.title
            return _public(item)
    raise HTTPException(status_code=404, detail="not found")


@_auth_app.delete("/items/{item_id}", status_code=204)
def _delete(item_id: int, request: Request):
    user = _require_auth(request)
    for index, item in enumerate(_items):
        if item["id"] == item_id and item["owner"] == user:
            del _items[index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@_auth_app.post("/__reset__")
def _reset():
    _items.clear()
    _counter["next"] = 1
    return {"reset": True}


@pytest.fixture(scope="module")
def auth_url():
    config = uvicorn.Config(_auth_app, host="127.0.0.1", port=0, log_level="error")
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
            with urllib.request.urlopen(url + "/openapi.json", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_authenticated_investigation_end_to_end(tmp_path, monkeypatch, auth_url):
    monkeypatch.setenv("SS_TEST_USER", "alice")
    monkeypatch.setenv("SS_TEST_PASS", PASSWORD)
    _items.clear()
    _counter["next"] = 1
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(
        name="auth-items", base_url=auth_url, reset_path="/__reset__",
        login_path="/login", login_username_env="SS_TEST_USER",
        login_password_env="SS_TEST_PASS")
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    verification = report["verification"]
    assert verification["failed"] == 0, verification
    assert verification["passed"] == verification["total"] > 5
    spec = service.get_spec(created["id"])
    auth = spec["collections"]["/items"]["auth"]
    assert auth["requires_auth"] is True
    assert auth["anonymous_status"] == 401
    # No secret value may appear in any persisted artifact.
    run_dir = service._dir(created["id"])
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in run_dir.rglob("*") if p.is_file())
    assert PASSWORD not in combined
    assert TOKEN not in combined


def test_cli_investigate_passes_login_recipe_to_scope(monkeypatch):
    captured = {}

    class FakeService:
        def create(self, scope):
            captured["scope"] = scope
            return {"id": "inv-cli-test"}

        def run(self, inv_id, **kwargs):
            return {"id": inv_id, "state": "failed", "error": "stop-after-create"}

    monkeypatch.setattr(cli, "InvestigationService", lambda: FakeService())
    args = cli.build_parser().parse_args([
        "investigate", "http://127.0.0.1:8000",
        "--login-path", "/login",
        "--login-username-env", "SS_TEST_USER",
        "--login-password-env", "SS_TEST_PASS",
        "--login-token-field", "data.token",
        "--persona-login", "bob:SS_BOB_USER:SS_BOB_PASS",
        "--persona-auth", "svc:SS_SVC_TOKEN",
    ])
    assert cli.cmd_investigate(args) == 1
    scope = captured["scope"]
    assert scope.login_path == "/login"
    assert scope.login_username_env == "SS_TEST_USER"
    assert scope.login_password_env == "SS_TEST_PASS"
    assert scope.login_token_field == "data.token"
    assert [p.name for p in scope.personas] == ["bob", "svc"]
    assert scope.personas[0].login_username_env == "SS_BOB_USER"
    assert scope.personas[1].auth_header_env == "SS_SVC_TOKEN"


def test_two_persona_isolation_end_to_end(tmp_path, monkeypatch, auth_url):
    from second_source.generic.scope import PersonaScope

    monkeypatch.setenv("SS_TEST_USER", "alice")
    monkeypatch.setenv("SS_TEST_PASS", PASSWORD)
    monkeypatch.setenv("SS_TEST_BOB_USER", "bob")
    monkeypatch.setenv("SS_TEST_BOB_PASS", "pw-bob-secret")
    _items.clear()
    _counter["next"] = 1
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(
        name="auth-items-two-persona", base_url=auth_url,
        reset_path="/__reset__", login_path="/login",
        login_username_env="SS_TEST_USER", login_password_env="SS_TEST_PASS",
        personas=(PersonaScope(
            name="bob", login_username_env="SS_TEST_BOB_USER",
            login_password_env="SS_TEST_BOB_PASS"),))
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    verification = report["verification"]
    assert verification["failed"] == 0, verification
    assert verification["passed"] == verification["total"]
    spec = service.get_spec(created["id"])
    auth = spec["collections"]["/items"]["auth"]
    assert auth["requires_auth"] is True
    assert auth["isolation"] == "per_user"
    run_dir = service._dir(created["id"])
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in run_dir.rglob("*") if p.is_file())
    for secret in (PASSWORD, TOKEN, "pw-bob-secret", "tok-bob-secret"):
        assert secret not in combined


EXP_TOKEN = "tok-expiring-secret"
_exp_app = FastAPI()
_exp_state: dict = {"seen": 0, "limit": 12, "items": [], "next": 1}


def _exp_require(request: Request) -> None:
    if request.headers.get("authorization") != f"Bearer {EXP_TOKEN}":
        raise HTTPException(status_code=401, detail="unauthorized")
    if _exp_state["seen"] >= _exp_state["limit"]:
        raise HTTPException(status_code=401, detail="token expired")
    _exp_state["seen"] += 1


@_exp_app.post("/login")
def _exp_login(payload: _LoginIn):
    if payload.username != "alice" or payload.password != PASSWORD:
        raise HTTPException(status_code=401, detail="bad credentials")
    _exp_state["seen"] = 0
    return {"access_token": EXP_TOKEN, "token_type": "bearer"}


@_exp_app.post("/items", status_code=201)
def _exp_create(payload: _ItemIn, request: Request):
    _exp_require(request)
    item = {"id": _exp_state["next"], "title": payload.title}
    _exp_state["next"] += 1
    _exp_state["items"].append(item)
    return item


@_exp_app.get("/items")
def _exp_list(request: Request):
    _exp_require(request)
    return list(_exp_state["items"])


@_exp_app.get("/items/{item_id}")
def _exp_get(item_id: int, request: Request):
    _exp_require(request)
    for item in _exp_state["items"]:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="not found")


@_exp_app.patch("/items/{item_id}")
def _exp_patch(item_id: int, payload: _ItemPatch, request: Request):
    _exp_require(request)
    for item in _exp_state["items"]:
        if item["id"] == item_id:
            if payload.title is not None:
                item["title"] = payload.title
            return item
    raise HTTPException(status_code=404, detail="not found")


@_exp_app.delete("/items/{item_id}", status_code=204)
def _exp_delete(item_id: int, request: Request):
    _exp_require(request)
    for index, item in enumerate(_exp_state["items"]):
        if item["id"] == item_id:
            del _exp_state["items"][index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@_exp_app.post("/__reset__")
def _exp_reset():
    _exp_state["items"] = []
    _exp_state["next"] = 1
    return {"reset": True}


@pytest.fixture(scope="module")
def expiring_url():
    config = uvicorn.Config(_exp_app, host="127.0.0.1", port=0,
                            log_level="error")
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
            with urllib.request.urlopen(url + "/openapi.json", timeout=2) as r:
                if r.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_token_expiry_pauses_for_reauth_then_completes(
        tmp_path, monkeypatch, expiring_url):
    monkeypatch.setenv("SS_EXP_USER", "alice")
    monkeypatch.setenv("SS_EXP_PASS", PASSWORD)
    _exp_state.update({"seen": 0, "items": [], "next": 1})
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(
        name="expiring-items", base_url=expiring_url,
        reset_path="/__reset__", login_path="/login",
        login_username_env="SS_EXP_USER", login_password_env="SS_EXP_PASS")
    created = service.create(scope)
    result: dict = {}
    thread = threading.Thread(
        target=lambda: result.update(service.run(created["id"])),
        daemon=True)
    thread.start()
    saw_waiting = False
    deadline = time.time() + 120
    while thread.is_alive() and time.time() < deadline:
        if service.get(created["id"])["state"] == "waiting_for_human_auth":
            saw_waiting = True
            service.set_control(created["id"], "resume")
        time.sleep(0.05)
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert saw_waiting, "run never paused for re-authentication"
    assert result["state"] == "completed", result
    assert result["verification"]["failed"] == 0, result.get("verification")


OAUTH_TOKEN = "tok-oauth-secret"
_oauth_app = FastAPI()
_oauth_state: dict = {"polls": 0, "items": [], "next": 1}


def _oauth_require(request: Request) -> None:
    if request.headers.get("authorization") != f"Bearer {OAUTH_TOKEN}":
        raise HTTPException(status_code=401, detail="unauthorized")


@_oauth_app.post("/device")
async def _device(request: Request):
    form = await request.form()
    if form.get("client_id") != "ss-client":
        raise HTTPException(status_code=400, detail="bad client")
    _oauth_state["polls"] = 0
    return {"device_code": "dev-code-123", "user_code": "ABCD-EFGH",
            "verification_uri": "http://127.0.0.1/activate",
            "interval": 0, "expires_in": 120}


@_oauth_app.post("/token")
async def _token(request: Request):
    form = await request.form()
    grant = form.get("grant_type")
    if grant == "urn:ietf:params:oauth:grant-type:device_code":
        if form.get("device_code") != "dev-code-123":
            return JSONResponse({"error": "expired_token"}, status_code=400)
        _oauth_state["polls"] += 1
        if _oauth_state["polls"] < 2:
            return JSONResponse({"error": "authorization_pending"},
                                status_code=400)
        return {"access_token": OAUTH_TOKEN, "token_type": "bearer"}
    if grant == "client_credentials":
        if form.get("client_id") == "ss-client" and \
                form.get("client_secret") == "cc-secret":
            return {"access_token": OAUTH_TOKEN, "token_type": "bearer"}
        return JSONResponse({"error": "invalid_client"}, status_code=401)
    return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)


@_oauth_app.post("/items", status_code=201)
def _oauth_create(payload: _ItemIn, request: Request):
    _oauth_require(request)
    item = {"id": _oauth_state["next"], "title": payload.title}
    _oauth_state["next"] += 1
    _oauth_state["items"].append(item)
    return item


@_oauth_app.get("/items")
def _oauth_list(request: Request):
    _oauth_require(request)
    return list(_oauth_state["items"])


@_oauth_app.get("/items/{item_id}")
def _oauth_get(item_id: int, request: Request):
    _oauth_require(request)
    for item in _oauth_state["items"]:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="not found")


@_oauth_app.patch("/items/{item_id}")
def _oauth_patch(item_id: int, payload: _ItemPatch, request: Request):
    _oauth_require(request)
    for item in _oauth_state["items"]:
        if item["id"] == item_id:
            if payload.title is not None:
                item["title"] = payload.title
            return item
    raise HTTPException(status_code=404, detail="not found")


@_oauth_app.delete("/items/{item_id}", status_code=204)
def _oauth_delete(item_id: int, request: Request):
    _oauth_require(request)
    for index, item in enumerate(_oauth_state["items"]):
        if item["id"] == item_id:
            del _oauth_state["items"][index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@_oauth_app.post("/__reset__")
def _oauth_reset():
    _oauth_state["items"] = []
    _oauth_state["next"] = 1
    return {"reset": True}


@pytest.fixture(scope="module")
def oauth_url():
    config = uvicorn.Config(_oauth_app, host="127.0.0.1", port=0,
                            log_level="error")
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
            with urllib.request.urlopen(url + "/openapi.json", timeout=2) as r:
                if r.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_device_flow_investigation_end_to_end(tmp_path, monkeypatch, oauth_url):
    monkeypatch.setenv("SS_OAUTH_CLIENT_ID", "ss-client")
    _oauth_state.update({"polls": 0, "items": [], "next": 1})
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(
        name="oauth-device-items", base_url=oauth_url,
        reset_path="/__reset__", login_path="/token",
        login_grant="device", device_authorization_path="/device",
        oauth_client_id_env="SS_OAUTH_CLIENT_ID")
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    assert report["verification"]["failed"] == 0, report["verification"]
    events = service.list_events(created["id"])
    device_events = [e for e in events if e["kind"] == "device_code"]
    assert device_events and device_events[0]["user_code"] == "ABCD-EFGH"
    run_dir = service._dir(created["id"])
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in run_dir.rglob("*")
        if p.is_file())
    assert OAUTH_TOKEN not in combined
    assert "dev-code-123" not in combined
