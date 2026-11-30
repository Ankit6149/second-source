"""Generic reconstructor: scope, demo end-to-end, emit, provider patches."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
import urllib.request

import pytest
import uvicorn

from second_source import providers
from second_source.demo_api import app as demo_app
from second_source.generic.scope import GenericScope, ScopeViolation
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


def test_scope_refuses_remote_without_authorization():
    scope = GenericScope(base_url="https://example.com")
    with pytest.raises(ScopeViolation):
        scope.validate_target()
    scope2 = GenericScope(base_url="https://example.com", allow_remote=True)
    with pytest.raises(ScopeViolation):
        scope2.validate_target()


def test_scope_refuses_metadata_and_out_of_scope_paths():
    with pytest.raises(ScopeViolation):
        GenericScope(base_url="http://169.254.169.254").validate_target()
    scope = GenericScope(base_url="http://127.0.0.1:8000",
                         allowed_paths=("/notes/**",))
    scope.check("GET", "/notes")
    with pytest.raises(ScopeViolation):
        scope.check("GET", "/admin")
    # A mount prefix like /api is fine; query strings are not.
    assert GenericScope(base_url="http://127.0.0.1:8000/api").base_url.endswith("/api")
    with pytest.raises(Exception):
        GenericScope(base_url="http://127.0.0.1:8000/api?key=1")


@pytest.fixture(scope="module")
def investigation(tmp_path_factory, demo_url):
    service = InvestigationService(tmp_path_factory.mktemp("runs"))
    scope = GenericScope(name="demo-notes", base_url=demo_url,
                         reset_path="/__reset__")
    created = service.create(scope)
    report = service.run(created["id"])
    return service, created["id"], report


def test_demo_reconstruction_fully_matches(investigation):
    service, inv_id, report = investigation
    assert report["state"] == "completed", report
    assert report["origin"] == "NON_AI"
    verification = report["verification"]
    assert verification["failed"] == 0, verification
    assert verification["passed"] == verification["total"] > 10
    spec = service.get_spec(inv_id)
    title = spec["collections"]["/notes"]["fields"]["title"]
    assert title["unique"] is True
    assert title["unique_case_insensitive"] is True
    assert title["trim"] is True
    assert title["nonempty"] is True
    priority = spec["collections"]["/notes"]["fields"]["priority"]
    assert priority["default"] == 3
    assert priority["minimum"] == 1 and priority["maximum"] == 5
    statuses = spec["collections"]["/notes"]["statuses"]
    assert statuses["create"] == 201 and statuses["conflict"] == 409
    # Item-route statuses must be the REAL reference behavior; a binding
    # failure once made both sides 422 and "passed" vacuously.
    assert statuses["get"] == 200
    assert statuses["update"] == 200
    assert statuses["delete"] == 204
    assert statuses["not_found"] == 404
    assert spec["collections"]["/notes"]["allow_unknown_fields"] is False
    bundle = service._load(inv_id, "verification.json")
    for obs in bundle["heldout_reference"]:
        assert "$" not in obs["path"], f"unresolved binding in {obs['name']}"


def test_emitted_project_passes_its_conformance(investigation, tmp_path):
    service, inv_id, _ = investigation
    out = tmp_path / "reconstructed"
    exported = service.export_project(inv_id, str(out))
    assert "app.py" in exported["files"]
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "test_conformance.py"],
        cwd=out, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_compare_detects_live_behavior(investigation):
    service, inv_id, _ = investigation
    result = service.compare(inv_id, [
        {"name": "c1", "method": "POST", "path": "/notes",
         "json": {"title": "  Probe Me  ", "priority": 2}, "intent": "trim"},
        {"name": "c2", "method": "POST", "path": "/notes",
         "json": {"title": "probe me"}, "intent": "case-insensitive unique"},
        {"name": "c3", "method": "GET", "path": "/notes/$c1.$id",
         "intent": "fetch"},
    ])
    assert result["failed"] == 0, result["mismatches"]


def test_patch_allowlist_and_proposal_parsing(monkeypatch):
    spec = {"collections": {"/notes": {
        "fields": {"title": {"type": "string"}}, "statuses": {"create": 201}}}}
    patched = providers.apply_patch(spec, [{
        "op": "set_field_rule", "collection": "/notes", "field": "title",
        "key": "unique", "value": True}])
    assert patched["collections"]["/notes"]["fields"]["title"]["unique"] is True
    with pytest.raises(providers.ProviderError):
        providers.apply_patch(spec, [{"op": "run_shell", "collection": "/notes"}])
    monkeypatch.setattr(providers, "chat", lambda *a, **k: {
        "model": "fake", "response_id": "r1", "input_tokens": 1,
        "output_tokens": 1,
        "text": '{"ops": [{"op": "set_status", "collection": "/notes",'
                ' "key": "create", "value": 200}]}'})
    monkeypatch.setenv("MODEL_API_KEY", "test-only")
    proposal = providers.propose_patch(spec=spec, public_summary="x",
                                       provider="muse")
    assert proposal["ops"][0]["value"] == 200


from pydantic import BaseModel as _BaseModel
from pydantic import Field as _Field


class _BookIn(_BaseModel):
    name: str
    pages: int = _Field(default=100, ge=1)
    rating: float = 0.0


class _BookPatch(_BaseModel):
    name: str | None = None
    pages: int | None = _Field(default=None, ge=1)
    rating: float | None = None


def _books_app():
    """Unseen-shape API: UUID ids, wrapped list + count, PATCH, wrappers."""
    import uuid

    from fastapi import FastAPI, HTTPException

    app = FastAPI(title="Books")
    books: list[dict] = []

    @app.post("/__reset__")
    def reset() -> dict:
        books.clear()
        return {"reset": True}

    @app.get("/books")
    def list_books() -> dict:
        return {"items": books, "total": len(books)}

    @app.post("/books", status_code=200)
    def create(payload: _BookIn) -> dict:
        book = {"book_id": str(uuid.uuid4()), **payload.model_dump()}
        books.append(book)
        return book

    @app.get("/books/{book_id}")
    def get(book_id: str) -> dict:
        for book in books:
            if book["book_id"] == book_id:
                return book
        raise HTTPException(404, "no such book")

    @app.patch("/books/{book_id}")
    def patch(book_id: str, payload: _BookPatch) -> dict:
        for book in books:
            if book["book_id"] == book_id:
                book.update({k: v for k, v in payload.model_dump().items()
                             if v is not None})
                return book
        raise HTTPException(404, "no such book")

    @app.delete("/books/{book_id}")
    def delete(book_id: str) -> dict:
        for index, book in enumerate(books):
            if book["book_id"] == book_id:
                return {"deleted": books.pop(index)}
        raise HTTPException(404, "no such book")

    return app


@pytest.fixture(scope="module")
def books_url():
    config = uvicorn.Config(_books_app(), host="127.0.0.1", port=0,
                            log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


def test_unseen_books_api_fully_matches(tmp_path, books_url):
    """Regression: list count meta + delete wrapper + UUID *._id fields."""
    service = InvestigationService(tmp_path / "books-runs")
    created = service.create(GenericScope(
        name="books", base_url=books_url, reset_path="/__reset__"))
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    assert report["verification"]["failed"] == 0, report["verification"]
    coll = service.get_spec(created["id"])["collections"]["/books"]
    assert coll["id_field"] == "book_id" and coll["id_kind"] == "uuid"
    assert coll["list_wrapper"] == "items"
    assert coll["list_meta"] == {"total": "count"}
    assert coll["delete_wrapper"] == "deleted"
    assert coll["statuses"]["create"] == 200


def test_mcp_full_engine_handshake(tmp_path, demo_url):
    pytest.importorskip("mcp")
    import asyncio

    from mcp import Client

    from second_source.mcp_server import create_server

    async def exercise() -> tuple[list[str], dict]:
        service = InvestigationService(tmp_path / "mcp-runs")
        async with Client(create_server(service)) as client:
            tools = await client.list_tools()
            names = [tool.name for tool in tools.tools]
            created = await client.call_tool(
                "second_source_create_investigation",
                {"base_url": demo_url, "reset_path": "/__reset__"})
            inv_id = created.structured_content["id"]
            ran = await client.call_tool(
                "second_source_run_investigation",
                {"investigation_id": inv_id})
            return names, ran.structured_content

    names, report = asyncio.run(exercise())
    for expected in ("second_source_list_targets",
                     "second_source_create_investigation",
                     "second_source_run_investigation",
                     "second_source_compare_behavior",
                     "second_source_export_project",
                     "second_source_compare_ledger"):
        assert expected in names
    assert report["state"] == "completed"
    assert report["verification"]["failed"] == 0


# --- Security-review regressions (v1 hardening) ---------------------------

def test_scope_rejects_encoded_and_smuggled_paths():
    scope = GenericScope(base_url="http://127.0.0.1:8000",
                         allowed_paths=("/notes/**",),
                         reset_path="/__reset__")
    for bad in ("/notes/%2e%2e/admin", "/notes/%5c../admin",
                "/notes/;../admin", "/notes/1?next=/admin",
                "/notes/1#frag", "/notes/../admin"):
        with pytest.raises(ScopeViolation):
            scope.check("GET", bad)
    # Reset exemption is POST-only now; discovery GET is infrastructure.
    scope.check("POST", "/__reset__")
    with pytest.raises(ScopeViolation):
        scope.check("DELETE", "/__reset__")
    scope.check("GET", "/openapi.json")
    with pytest.raises(ScopeViolation):
        scope.check("POST", "/openapi.json")


def test_scope_refuses_provider_key_env_and_private_remote(monkeypatch):
    monkeypatch.setenv("MODEL_API_KEY", "do-not-leak")
    scope = GenericScope(base_url="http://127.0.0.1:8000",
                         auth_header_env="MODEL_API_KEY")
    with pytest.raises(ScopeViolation):
        scope.auth_headers()
    private = GenericScope(base_url="http://192.168.1.10:8000",
                           allow_remote=True,
                           authorization="I own this test server")
    with pytest.raises(ScopeViolation):
        private.validate_target()
    ok = GenericScope(base_url="http://192.168.1.10:8000",
                      allow_remote=True,
                      authorization="my private internal lab server")
    ok.validate_target()  # explicitly-worded private opt-in passes
    with pytest.raises(ScopeViolation):
        GenericScope(base_url="http://[::ffff:169.254.169.254]",
                     allow_remote=True,
                     authorization="my private internal lab").validate_target()
    # CGNAT / non-global space needs the explicit private wording too.
    with pytest.raises(ScopeViolation):
        GenericScope(base_url="http://100.64.0.1:8000", allow_remote=True,
                     authorization="I own this test server").validate_target()


def test_tight_paths_still_discover_openapi(tmp_path, demo_url):
    service = InvestigationService(tmp_path / "tight")
    created = service.create(GenericScope(
        name="tight", base_url=demo_url,
        allowed_paths=("/notes/**",), reset_path="/__reset__"))
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    assert report["verification"]["failed"] == 0


def test_scrub_covers_common_credential_names():
    from second_source.generic.normalize import scrub_sensitive

    data = {"token": "abc", "refresh_token": "r", "pwd": "p",
            "session": "s", "note": "Bearer abc.def.ghi",
            "author": "kept", "title": "kept too"}
    out = scrub_sensitive(data)
    assert out["token"] == "<redacted>"
    assert out["refresh_token"] == "<redacted>"
    assert out["pwd"] == "<redacted>"
    assert out["session"] == "<redacted>"
    assert out["note"] == "<redacted>"
    assert out["author"] == "kept" and out["title"] == "kept too"


def test_custom_steps_heldout_is_mutated():
    from second_source.generic.service import _mutate_steps

    steps = [{"name": "a", "method": "POST", "path": "/notes",
              "json": {"title": "Milk", "ref": "$a.$id"}}]
    mutated = _mutate_steps(steps, seed=42)
    assert mutated[0]["json"]["title"] != "Milk"
    assert mutated[0]["json"]["ref"] == "$a.$id"
    assert steps[0]["json"]["title"] == "Milk"  # originals untouched


def test_export_refuses_overwrite(investigation, tmp_path):
    service, inv_id, _ = investigation
    out = tmp_path / "existing"
    out.mkdir()
    (out / "app.py").write_text("# mine, do not clobber", encoding="utf-8")
    with pytest.raises(FileExistsError):
        service.export_project(inv_id, str(out))
    assert (out / "app.py").read_text(encoding="utf-8") == "# mine, do not clobber"
    exported = service.export_project(inv_id, str(out), overwrite=True)
    assert "app.py" in exported["files"]


def test_http_api_host_token_and_remote_gates(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from second_source.generic.http_api import create_app

    client = TestClient(create_app(InvestigationService(tmp_path / "http")))
    rebinding = client.get("/engine/v1/health",
                           headers={"host": "evil.example"})
    assert rebinding.status_code == 421
    remote = client.post("/engine/v1/investigations", json={
        "base_url": "http://203.0.113.9:8000", "allow_remote": True,
        "authorization": "I own this test server"})
    assert remote.status_code == 400
    monkeypatch.setenv("SECOND_SOURCE_ENGINE_TOKEN", "s3cret")
    guarded = TestClient(create_app(InvestigationService(tmp_path / "http2")))
    assert guarded.get("/engine/v1/targets").status_code == 401
    ok = guarded.get("/engine/v1/targets",
                     headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200
    assert guarded.get("/engine/v1/health").status_code == 200
