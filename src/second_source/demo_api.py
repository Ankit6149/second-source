"""Bundled demo reference: a small Notes API with discoverable quirks.

`second-source demo` reconstructs THIS api end-to-end (probe -> spec ->
candidate -> held-out verification -> emitted project) with no model key
and no external service. The quirks below are never told to the engine;
the probe wave has to find them:

- titles are trimmed and must be non-empty,
- titles are unique case-insensitively (409 on conflict),
- priority defaults to 3 and must stay within 1..5,
- unknown fields are rejected, missing notes return 404.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

app = FastAPI(title="Second Source Demo Notes API", version="1.0.0")

_notes: list[dict] = []
_counter = {"next": 1}


def _reset_state() -> None:
    _notes.clear()
    _counter["next"] = 1


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    priority: int = Field(default=3, ge=1, le=5)
    done: bool = False

    @field_validator("title")
    @classmethod
    def _trim_title(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("title must not be blank")
        return trimmed


class NoteOut(BaseModel):
    id: int
    title: str
    priority: int
    done: bool
    created_at: str


def _find(note_id: int) -> dict:
    for note in _notes:
        if note["id"] == note_id:
            return note
    raise HTTPException(status_code=404, detail="note not found")


def _check_title(title: str, exclude_id: int | None = None) -> None:
    for note in _notes:
        if note["id"] != exclude_id and note["title"].casefold() == title.casefold():
            raise HTTPException(status_code=409, detail="title already exists")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "demo-notes"}


@app.post("/__reset__")
def reset() -> dict:
    _reset_state()
    return {"reset": True}


@app.get("/notes", response_model=list[NoteOut])
def list_notes() -> list[dict]:
    return list(_notes)


@app.post("/notes", response_model=NoteOut, status_code=201)
def create_note(payload: NoteIn) -> dict:
    _check_title(payload.title)
    note = {
        "id": _counter["next"],
        "title": payload.title,
        "priority": payload.priority,
        "done": payload.done,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    _counter["next"] += 1
    _notes.append(note)
    return note


@app.get("/notes/{note_id}", response_model=NoteOut)
def get_note(note_id: int) -> dict:
    return _find(note_id)


@app.put("/notes/{note_id}", response_model=NoteOut)
def update_note(note_id: int, payload: NoteIn) -> dict:
    note = _find(note_id)
    _check_title(payload.title, exclude_id=note_id)
    note.update({"title": payload.title, "priority": payload.priority,
                 "done": payload.done})
    return note


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int) -> None:
    _notes.remove(_find(note_id))
    return None
