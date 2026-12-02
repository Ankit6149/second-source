"""Persistent emitted projects: with SECOND_SOURCE_STATE_FILE set, the
emitted app survives restarts (items and id counters), instead of
losing all state when the process exits."""
from __future__ import annotations

import os
import subprocess
import sys

from second_source.generic.emit import emit_project

_SPEC = {
    "target": "persist-items",
    "collections": {
        "/items": {
            "item_path": "/items/{id}", "id_field": "id", "id_kind": "int",
            "fields": {"title": {"type": "string", "required": True}},
            "server_fields": ["id"], "response_fields": None,
            "list_wrapper": None,
            "statuses": {"list": 200, "get": 200, "create": 201,
                         "update": 200, "delete": 204, "not_found": 404,
                         "delete_missing": 404, "validation": 422,
                         "conflict": 409, "unauthorized": 401,
                         "forbidden": 403},
            "error_templates": {},
            "auth": {"requires_auth": False},
            "pagination": {"style": "unknown"},
            "allow_unknown_fields": True,
            "delete_returns_item": False,
        },
    },
    "standalone": [], "hypotheses": [], "unknowns": [],
}

_CREATE = """
from fastapi.testclient import TestClient
from app import app
c = TestClient(app)
r = c.post('/items', json={'title': 'persist-me'})
assert r.status_code == 201, r.text
print('created', r.json())
"""

_VERIFY = """
from fastapi.testclient import TestClient
from app import app
c = TestClient(app)
items = c.get('/items').json()
titles = [i['title'] for i in items]
assert 'persist-me' in titles, titles
r = c.post('/items', json={'title': 'second'})
assert r.status_code == 201, r.text
assert r.json()['id'] == 2, r.json()
print('restart-ok', titles)
"""


def _run(code: str, out, state_file) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["SECOND_SOURCE_STATE_FILE"] = str(state_file)
    return subprocess.run([sys.executable, "-c", code], cwd=out, env=env,
                          capture_output=True, text=True, timeout=120)


def test_emitted_project_survives_restart_with_state_file(tmp_path):
    out = tmp_path / "reconstructed"
    emit_project(out_dir=out, spec=_SPEC,
                 verification={"score": "0/0", "verdict": "cannot_verify"},
                 public_steps=[], public_observations=[])
    state_file = tmp_path / "state.db"
    first = _run(_CREATE, out, state_file)
    assert first.returncode == 0, first.stdout + first.stderr
    second = _run(_VERIFY, out, state_file)
    assert second.returncode == 0, second.stdout + second.stderr
    assert "restart-ok" in second.stdout
