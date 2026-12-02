"""Emit a standalone, runnable project from a verified BehavioralSpec.

The emitted `app.py` embeds the exact candidate-interpreter source that
verification executed (extracted from candidate.py between its EMBED
markers), so the shipped app cannot drift from the measured behavior.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import candidate as _candidate_module

_APP_HEADER = '''"""Reconstructed with Second Source from black-box evidence.

Behavior is defined by spec.json and executed by the embedded
interpreter below — the same code the verifier measured.
Run:  pip install -r requirements.txt && uvicorn app:app --port 8000
"""
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

'''

_APP_FOOTER = '''

SPEC = json.loads((Path(__file__).parent / "spec.json").read_text(encoding="utf-8"))
_engine = CandidateApp(SPEC)

# Optional persistence: set SECOND_SOURCE_STATE_FILE to a SQLite path
# and collection state (items, id counters, per-user owners) survives
# restarts. Unset (default) keeps the measured in-memory behavior.
_STATE_FILE = os.environ.get("SECOND_SOURCE_STATE_FILE", "")


def _load_state() -> None:
    if not _STATE_FILE or not Path(_STATE_FILE).exists():
        return
    try:
        with sqlite3.connect(_STATE_FILE) as conn:
            row = conn.execute(
                "SELECT payload FROM ss_state WHERE id = 1").fetchone()
        if not row:
            return
        data = json.loads(row[0])
    except Exception:
        return
    for key, value in (data.get("store") or {}).items():
        if key in _engine._store and isinstance(value, list):
            _engine._store[key] = value
    for key, value in (data.get("counters") or {}).items():
        if key in _engine._counters:
            _engine._counters[key] = int(value)
    for key, value in (data.get("owners") or {}).items():
        if key in _engine._owners and isinstance(value, dict):
            _engine._owners[key] = {str(k): str(v) for k, v in value.items()}


def _save_state() -> None:
    if not _STATE_FILE:
        return
    payload = json.dumps({
        "store": _engine._store,
        "counters": _engine._counters,
        "owners": _engine._owners,
    }, default=str)
    try:
        with sqlite3.connect(_STATE_FILE) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS ss_state "
                "(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
            conn.execute(
                "INSERT OR REPLACE INTO ss_state (id, payload) "
                "VALUES (1, ?)", (payload,))
            conn.commit()
    except Exception:
        pass


_load_state()

app = FastAPI(title="Second Source reconstruction", version="1.0.0")


@app.get("/")
def index():
    return {
        "reconstructed_by": "second-source",
        "target": SPEC.get("target"),
        "collections": list(SPEC.get("collections", {})),
        "standalone": [r["method"] + " " + r["path"] for r in SPEC.get("standalone", [])],
        "note": "In-memory reconstruction. See REPORT.md for measured conformance and unknowns.",
    }


@app.post("/__reset__")
def reset():
    _engine.reset()
    _save_state()
    return {"reset": True}


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def dispatch(path: str, request: Request):
    payload = None
    raw = await request.body()
    if raw:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = None
    _cred = request.headers.get("authorization") \
        or request.headers.get("cookie") or ""
    authenticated = bool(_cred)
    actor = hashlib.sha256(_cred.encode()).hexdigest()[:12] \
        if _cred else "anonymous"
    status, body = _engine.handle(request.method, "/" + path, payload,
                                  authenticated=authenticated, actor=actor,
                                  query=dict(request.query_params))
    if request.method != "GET":
        _save_state()
    if body is None:
        return Response(status_code=status)
    return JSONResponse(status_code=status, content=body)
'''

_TEST = '''"""Conformance replay: public probe cases against this reconstruction.

Run: pip install pytest httpx && python -m pytest -q
Success bodies must match the reference observations after volatile
normalization; error cases must match on status.
"""
import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from app import app

CASES = json.loads((Path(__file__).parent / "conformance_cases.json").read_text(encoding="utf-8"))
UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
TS_RE = re.compile(r"^\\d{4}-\\d{2}-\\d{2}[T ]\\d{2}:\\d{2}")
BIND_RE = re.compile(r"\\$([A-Za-z_][\\w-]*)\\.([\\w.$\\[\\]]+)")


def normalize(value, field=None):
    if isinstance(value, str) and UUID_RE.match(value):
        return "<uuid>"
    if isinstance(value, str) and TS_RE.match(value):
        return "<timestamp>"
    if field and (field.lower() == "id" or field.lower().endswith("_id")):
        if isinstance(value, (str, int)):
            return "<id>"
    if isinstance(value, dict):
        return {k: normalize(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, field) for v in value]
    return value


def find_id(payload):
    for key, value in (payload or {}).items():
        if (key.lower() == "id" or key.lower().endswith("_id")) and isinstance(value, (str, int)):
            return value
        if isinstance(value, str) and UUID_RE.match(value):
            return value
    raise KeyError("no id")


def missing_variant(payload):
    ident = find_id(payload)
    if isinstance(ident, int):
        return 999999999
    if isinstance(ident, str) and UUID_RE.match(ident):
        return "00000000-0000-4000-8000-000000000999"
    return f"missing-{ident}"


def _step_into(node, part):
    if part == "$id":
        return find_id(node)
    if part == "$missing":
        return missing_variant(node)
    return node[part]


def resolve(value, results):
    if isinstance(value, str):
        def sub(m):
            node = results[m.group(1)]
            for part in m.group(2).split("."):
                node = _step_into(node, part)
            return str(node)
        whole = BIND_RE.fullmatch(value)
        if whole:
            node = results[whole.group(1)]
            for part in whole.group(2).split("."):
                node = _step_into(node, part)
            return node
        return BIND_RE.sub(sub, value)
    if isinstance(value, dict):
        return {k: resolve(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, results) for v in value]
    return value


def test_public_conformance():
    client = TestClient(app)
    results = {}
    failures = []
    for case in CASES:
        path = resolve(case["path_template"], results)
        payload = resolve(case.get("request_template"), results)
        resp = client.request(case["method"], str(path), json=payload)
        body = resp.json() if resp.content else None
        results[case["name"]] = body
        if resp.status_code != case["expected_status"]:
            failures.append(f"{case['name']}: status {resp.status_code} != {case['expected_status']}")
        elif case["expected_status"] < 400 and normalize(body) != case["expected_normalized"]:
            failures.append(f"{case['name']}: body mismatch")
    assert not failures, "\\n".join(failures)
'''


def _embed_source() -> str:
    source = Path(_candidate_module.__file__).read_text(encoding="utf-8")
    start = source.index("# --- EMBED START ---")
    end = source.index("# --- EMBED END ---")
    block = source[start:end].splitlines()[1:]
    return "\n".join(block).strip() + "\n"


def emit_project(*, out_dir: str | Path, spec: dict[str, Any],
                 verification: dict[str, Any],
                 public_steps: list[dict[str, Any]],
                 public_observations: list[dict[str, Any]] | None = None,
                 investigation_id: str = "", origin: str = "NON_AI",
                 overwrite: bool = False) -> list[str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not overwrite:
        conflicts = [name for name in (
            "app.py", "spec.json", "conformance_cases.json",
            "test_conformance.py", "requirements.txt", "REPORT.md",
            "README.md") if (out / name).exists()]
        if conflicts:
            raise FileExistsError(
                f"refusing to overwrite existing files in {out}: "
                f"{conflicts} (pass overwrite=True or choose a new/empty "
                "directory)")
    expected = {o["name"]: o for o in (public_observations or [])}
    cases = []
    for step in public_steps:
        hit = expected.get(step["name"])
        if hit and not hit.get("transport_error"):
            cases.append({
                "name": step["name"], "method": step["method"],
                "path_template": step["path"],
                "request_template": step.get("json"),
                "expected_status": int(hit["status"]),
                "expected_normalized": hit.get("normalized"),
            })
    files: dict[str, str] = {
        "app.py": _APP_HEADER + _embed_source() + _APP_FOOTER,
        "spec.json": json.dumps(spec, indent=2),
        "conformance_cases.json": json.dumps(cases, indent=2),
        "test_conformance.py": _TEST,
        "requirements.txt": "fastapi>=0.110\nuvicorn>=0.29\n",
        "REPORT.md": (
            f"# Reconstruction report\n\n"
            f"- Investigation: `{investigation_id}`\n"
            f"- Origin: **{origin}**\n"
            f"- Held-out verification: **{verification.get('score')}** "
            f"({verification.get('verdict')})\n\n"
            "The held-out cases were never shown to inference. "
            "Unknowns and hypotheses are listed in `spec.json`.\n"
        ),
        "README.md": (
            "# Reconstructed API (Second Source)\n\n"
            "Independent reconstruction built from authorized black-box "
            "observations of the reference API.\n\n"
            "```bash\npip install -r requirements.txt\n"
            "uvicorn app:app --port 8000\n```\n\n"
            "- `spec.json` — the inferred behavioral specification "
            "(hypotheses + unknowns included)\n"
            "- `REPORT.md` — measured held-out conformance\n"
            "- `test_conformance.py` — replay of the public probe cases\n\n"
            "State is in-memory by default; set "
            "`SECOND_SOURCE_STATE_FILE=state.db` to persist it in "
            "SQLite across restarts. `POST /__reset__` clears it.\n"
        ),
    }
    for name, content in files.items():
        (out / name).write_text(content, encoding="utf-8")
    return sorted(files)

