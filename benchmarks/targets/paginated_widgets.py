"""Benchmark target: paginated widgets (limit/offset list semantics)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel

CASE = {
    "id": "paginated-widgets",
    "title": "Paginated widgets (limit/offset)",
    "scope": {"reset_path": "/__reset__"},
    "env": {},
    "personas": [],
}

app = FastAPI(title="bench-paginated-widgets")
_items: list[dict] = []
_counter = {"next": 1}


class WidgetIn(BaseModel):
    title: str


class WidgetPatch(BaseModel):
    title: str | None = None


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/items", status_code=201)
def create(payload: WidgetIn):
    item = {"id": _counter["next"], "title": payload.title}
    _counter["next"] += 1
    _items.append(item)
    return item


@app.get("/items")
def list_items(limit: int | None = None, offset: int = 0):
    sliced = _items[offset:]
    if limit is not None:
        sliced = sliced[:limit]
    return sliced


@app.get("/items/{item_id}")
def get_item(item_id: int):
    for item in _items:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="not found")


@app.patch("/items/{item_id}")
def patch_item(item_id: int, payload: WidgetPatch):
    for item in _items:
        if item["id"] == item_id:
            if payload.title is not None:
                item["title"] = payload.title
            return item
    raise HTTPException(status_code=404, detail="not found")


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int):
    for index, item in enumerate(_items):
        if item["id"] == item_id:
            del _items[index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@app.post("/__reset__")
def reset():
    _items.clear()
    _counter["next"] = 1
    return {"reset": True}
