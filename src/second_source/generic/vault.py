"""Local session vault: captured cookies/tokens, OS-protected at rest.

Captured browser sessions are credentials. They are stored only on
the operator's machine under ``~/.second-source/vault/<ref>.json``,
encrypted with Windows DPAPI (per-user) where available; elsewhere
they fall back to owner-only file permissions and the payload is
labelled accordingly. Nothing here ever leaves the machine, and
specs/reports store only the vault *reference name*.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Any


class VaultError(RuntimeError):
    pass


def _dpapi_protect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(blob_in), None, None, None, None, 0,
            ctypes.byref(blob_out)):
        raise VaultError("DPAPI CryptProtectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    blob_out = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0,
            ctypes.byref(blob_out)):
        raise VaultError("DPAPI CryptUnprotectData failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def _valid_ref(ref: str) -> str:
    clean = ref.strip()
    if not clean or not all(ch.isalnum() or ch in "-_" for ch in clean):
        raise VaultError(f"invalid vault reference: {ref!r}")
    return clean


class Vault:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else (
            Path.home() / ".second-source" / "vault")
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def protection(self) -> str:
        return "dpapi" if sys.platform == "win32" else "file-permissions"

    def _path(self, ref: str) -> Path:
        return self.root / f"{_valid_ref(ref)}.json"

    def put(self, ref: str, payload: dict[str, Any]) -> Path:
        raw = json.dumps(payload, default=str).encode("utf-8")
        if sys.platform == "win32":
            stored = {"protection": "dpapi",
                      "data": base64.b64encode(_dpapi_protect(raw)).decode()}
        else:
            stored = {"protection": "file-permissions",
                      "data": base64.b64encode(raw).decode()}
        path = self._path(ref)
        path.write_text(json.dumps(stored, indent=2), encoding="utf-8")
        if os.name == "posix":
            try:
                path.chmod(0o600)
            except OSError:
                pass
        return path

    def get(self, ref: str) -> dict[str, Any]:
        path = self._path(ref)
        if not path.exists():
            raise VaultError(f"no captured session named {ref!r}")
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            data = base64.b64decode(stored["data"])
            if stored.get("protection") == "dpapi":
                data = _dpapi_unprotect(data)
            payload = json.loads(data.decode("utf-8"))
        except VaultError:
            raise
        except Exception as err:
            raise VaultError(f"cannot read captured session {ref!r}") from err
        if not isinstance(payload, dict):
            raise VaultError(f"captured session {ref!r} is malformed")
        return payload

    def delete(self, ref: str) -> None:
        path = self._path(ref)
        if path.exists():
            path.unlink()

    def list_refs(self) -> list[str]:
        return sorted(p.stem for p in self.root.glob("*.json"))
