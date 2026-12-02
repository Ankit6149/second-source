"""Benchmark target: notes API with behavioral quirks.

Quirks under test: title whitespace trimming, empty-title rejection,
case-insensitive unique titles (409), priority default 3 bounded
1..5, unknown-field rejection.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

CASE = {
    "id": "notes-quirks",
    "title": "Notes API with validation quirks",
    "scope": {"reset_path": "/__reset__"},
    "env": {},
    "personas": [],
}

app = FastAPI(title="bench-notes-quirks")
_items: list[dict] = []
_counter = {"next": 1}


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    priority: int = Field(default=3, ge=1, le=5)
    done: bool = False


class NotePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    done: bool | None = None


def _clean_title(raw: str) -> str:
    title = raw.strip()
    if not title:
        raise HTTPException(status_code=422, detail="title must not be empty")
    return title


def _check_unique(title: str, exclude_id: int | None = None) -> None:
    for item in _items:
        if item["id"] != exclude_id and \
                item["title"].lower() == title.lower():
            raise HTTPException(status_code=409, detail="title already exists")


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/notes", status_code=201)
def create(payload: NoteIn):
    title = _clean_title(payload.title)
    _check_unique(title)
    item = {"id": _counter["next"], "title": title,
            "priority": payload.priority, "done": payload.done,
            "created_at": datetime.now(timezone.utc).isoformat()}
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
                title = _clean_title(payload.title)
                _check_unique(title, exclude_id=note_id)
                item["title"] = title
            if payload.priority is not None:
                item["priority"] = payload.priority
            if payload.done is not None:
                item["done"] = payload.done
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
