"""Pagination inference: limit/offset list semantics must be probed,
recorded in the spec, and reproduced by the candidate on held-out
cases — not left as a blanket unknown."""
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


class _WidgetIn(BaseModel):
    title: str


class _WidgetPatch(BaseModel):
    title: str | None = None


_app = FastAPI()
_items: list[dict] = []
_counter = {"next": 1}


@_app.post("/items", status_code=201)
def _create(payload: _WidgetIn):
    item = {"id": _counter["next"], "title": payload.title}
    _counter["next"] += 1
    _items.append(item)
    return item


@_app.get("/items")
def _list(limit: int | None = None, offset: int = 0):
    sliced = _items[offset:]
    if limit is not None:
        sliced = sliced[:limit]
    return sliced


@_app.get("/items/{item_id}")
def _get(item_id: int):
    for item in _items:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="not found")


@_app.patch("/items/{item_id}")
def _patch(item_id: int, payload: _WidgetPatch):
    for item in _items:
        if item["id"] == item_id:
            if payload.title is not None:
                item["title"] = payload.title
            return item
    raise HTTPException(status_code=404, detail="not found")


@_app.delete("/items/{item_id}", status_code=204)
def _delete(item_id: int):
    for index, item in enumerate(_items):
        if item["id"] == item_id:
            del _items[index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@_app.post("/__reset__")
def _reset():
    _items.clear()
    _counter["next"] = 1
    return {"reset": True}


@pytest.fixture(scope="module")
def paged_url():
    config = uvicorn.Config(_app, host="127.0.0.1", port=0, log_level="error")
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
            with urllib.request.urlopen(url + "/items", timeout=2) as resp:
                if resp.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    yield url
    server.should_exit = True


def test_limit_offset_pagination_inferred_and_verified(tmp_path, paged_url):
    _items.clear()
    _counter["next"] = 1
    service = InvestigationService(tmp_path / "runs")
    scope = GenericScope(name="paged-items", base_url=paged_url,
                         reset_path="/__reset__")
    created = service.create(scope)
    report = service.run(created["id"])
    assert report["state"] == "completed", report
    assert report["verification"]["failed"] == 0, report["verification"]
    assert report["verification"]["passed"] == report["verification"]["total"]
    spec = service.get_spec(created["id"])
    pagination = spec["collections"]["/items"]["pagination"]
    assert pagination["style"] == "limit_offset"
    assert pagination["limit_param"] == "limit"
    assert pagination["offset_param"] == "offset"
    assert not any("pagination" in u for u in report.get("unknowns", [])), \
        report.get("unknowns")
