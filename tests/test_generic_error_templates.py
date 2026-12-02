"""Distinct error bodies for missing vs empty required strings.

The fixture rejects a *missing* title with a FastAPI list-detail 422
and an *empty-after-trim* title with a custom string-detail 422. The
reconstruction must keep those error classes apart (found by the
public benchmark corpus: notes-quirks scored 15/16 without this).
"""
from __future__ import annotations

import threading
import time
import urllib.request

import pytest
import uvicorn
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

from second_source.generic.scope import GenericScope
from second_source.generic.service import InvestigationService

app = FastAPI(title="error-template-fixture")
_items: list[dict] = []
_counter = {"next": 1}


class NoteIn(BaseModel):
    title: str


class NotePatch(BaseModel):
    title: str | None = None


def _clean(raw: str) -> str:
    title = raw.strip()
    if not title:
        raise HTTPException(status_code=422, detail="title must not be empty")
    return title


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/notes", status_code=201)
def create(payload: NoteIn):
    item = {"id": _counter["next"], "title": _clean(payload.title)}
    _counter["next"] += 1
    _items.append(item)
    return item


@app.get("/notes")
def list_notes():
    return list(_items)


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    for item in _items:
        if item["id"] == note_id:
            return item
    raise HTTPException(status_code=404, detail="not found")


@app.patch("/notes/{note_id}")
def patch_note(note_id: int, payload: NotePatch):
    for item in _items:
        if item["id"] == note_id:
            if payload.title is not None:
                item["title"] = _clean(payload.title)
            return item
    raise HTTPException(status_code=404, detail="not found")


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    for index, item in enumerate(_items):
        if item["id"] == note_id:
            del _items[index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@app.post("/__reset__")
def reset():
    _items.clear()
    _counter["next"] = 1
    return {"reset": True}


@pytest.fixture(scope="module")
def investigation(tmp_path_factory):
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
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
    service = InvestigationService(tmp_path_factory.mktemp("runs"))
    scope = GenericScope(name="error-templates", base_url=url,
                         reset_path="/__reset__")
    created = service.create(scope)
    report = service.run(created["id"])
    yield service, created["id"], report
    server.should_exit = True


def test_empty_error_template_is_recorded(investigation):
    service, inv_id, _report = investigation
    spec = service.get_spec(inv_id)
    coll = spec["collections"]["/notes"]
    templates = coll["error_templates"]
    assert templates.get("empty") == {"detail": "title must not be empty"}, \
        templates
    assert coll["statuses"]["empty"] == 422
    # The missing-field template stays the distinct FastAPI shape.
    assert isinstance(templates["validation"]["detail"], list), templates


def test_missing_vs_empty_errors_fully_match(investigation):
    _service, _inv_id, report = investigation
    assert report["state"] == "completed", report
    verification = report["verification"]
    assert verification["failed"] == 0, verification
    assert verification["passed"] == verification["total"] > 10
    assert verification["verdict"] == "match_on_measured_cases"
