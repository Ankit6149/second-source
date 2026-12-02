"""Benchmark target: authenticated items with per-user isolation.

JSON login for two seeded users; every item route requires a bearer
token and users only ever see their own items (404 across owners).
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

CASE = {
    "id": "auth-items",
    "title": "Authenticated items with per-user isolation",
    "scope": {
        "reset_path": "/__reset__",
        "login_path": "/login",
        "login_username_env": "SS_BENCH_USER",
        "login_password_env": "SS_BENCH_PASS",
    },
    "env": {
        "SS_BENCH_USER": "alice",
        "SS_BENCH_PASS": "bench-alice-pw",
        "SS_BENCH_BOB_USER": "bob",
        "SS_BENCH_BOB_PASS": "bench-bob-pw",
    },
    "personas": [{
        "name": "bob",
        "login_username_env": "SS_BENCH_BOB_USER",
        "login_password_env": "SS_BENCH_BOB_PASS",
    }],
}

app = FastAPI(title="bench-auth-items")
_USERS = {"alice": ("bench-alice-pw", "bench-tok-alice"),
          "bob": ("bench-bob-pw", "bench-tok-bob")}
_items: list[dict] = []
_counter = {"next": 1}


class LoginIn(BaseModel):
    username: str
    password: str


class ItemIn(BaseModel):
    title: str


class ItemPatch(BaseModel):
    title: str | None = None


def _user(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    for name, (_pw, token) in _USERS.items():
        if auth == f"Bearer {token}":
            return name
    raise HTTPException(status_code=401, detail="unauthorized")


def _public(item: dict) -> dict:
    return {"id": item["id"], "title": item["title"]}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/login")
def login(payload: LoginIn):
    record = _USERS.get(payload.username)
    if record is None or payload.password != record[0]:
        raise HTTPException(status_code=401, detail="bad credentials")
    return {"access_token": record[1], "token_type": "bearer"}


@app.post("/items", status_code=201)
def create(payload: ItemIn, request: Request):
    user = _user(request)
    item = {"id": _counter["next"], "title": payload.title, "owner": user}
    _counter["next"] += 1
    _items.append(item)
    return _public(item)


@app.get("/items")
def list_items(request: Request):
    user = _user(request)
    return [_public(i) for i in _items if i["owner"] == user]


@app.get("/items/{item_id}")
def get_item(item_id: int, request: Request):
    user = _user(request)
    for item in _items:
        if item["id"] == item_id and item["owner"] == user:
            return _public(item)
    raise HTTPException(status_code=404, detail="not found")


@app.patch("/items/{item_id}")
def patch_item(item_id: int, payload: ItemPatch, request: Request):
    user = _user(request)
    for item in _items:
        if item["id"] == item_id and item["owner"] == user:
            if payload.title is not None:
                item["title"] = payload.title
            return _public(item)
    raise HTTPException(status_code=404, detail="not found")


@app.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: int, request: Request):
    user = _user(request)
    for index, item in enumerate(_items):
        if item["id"] == item_id and item["owner"] == user:
            del _items[index]
            return Response(status_code=204)
    raise HTTPException(status_code=404, detail="not found")


@app.post("/__reset__")
def reset():
    _items.clear()
    _counter["next"] = 1
    return {"reset": True}
