"""Encrypted local secret storage.

On Windows, secrets are encrypted with DPAPI (CryptProtectData) bound to the
current Windows user - another account, or a copy of the file on another
machine, cannot decrypt them. Elsewhere the file is written with 0600
permissions (best available without extra dependencies).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

_ENTROPY = b"ATLAS-local-secret-v1"


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(b: bytes) -> BLOB:
        buf = ctypes.create_string_buffer(b, len(b))
        return BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    inp, ent, out = blob(data), blob(_ENTROPY), BLOB()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(inp), None, ctypes.byref(ent), None, None, 0x1, ctypes.byref(out))  # 0x1 = UI forbidden
    if not ok:
        raise OSError("DPAPI operation failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def save(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value).encode()
    if sys.platform == "win32":
        path.write_bytes(b"DPAPI1" + _dpapi(raw, True))
    else:
        path.write_bytes(b"PLAIN1" + raw)
        os.chmod(path, 0o600)


def load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = path.read_bytes()
    if data.startswith(b"DPAPI1"):
        return json.loads(_dpapi(data[6:], False))
    if data.startswith(b"PLAIN1"):
        return json.loads(data[6:])
    return None


def delete(path: Path) -> None:
    if path.exists():
        path.write_bytes(os.urandom(max(64, path.stat().st_size)))
        path.unlink()
