"""Encrypted, portable backups and the weekly self-check.

Backup format (.atlasbak): b"ATLASBAK1" | 16-byte salt | 12-byte nonce | AES-256-GCM(zip of database + documents).
The key is derived from your password with scrypt (n=2^15), so the file is useless without it.
"""

from __future__ import annotations

import io
import os
import shutil
import sqlite3
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atlas.config import Settings

MAGIC = b"ATLASBAK1"


class BackupError(ValueError):
    pass


def _key(password: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())


def default_folder(settings: Settings) -> Path:
    onedrive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
    if onedrive and Path(onedrive).exists():
        return Path(onedrive) / "ATLAS Backups"
    return settings.data_dir / "backups" / "encrypted"


def create(settings: Settings, password: str, folder: str | None = None) -> Path:
    if len(password) < 10:
        raise BackupError("Use a password of at least 10 characters.")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    db_path = Path(settings.db_url.removeprefix("sqlite:///"))
    if not db_path.exists():
        raise BackupError("No database to back up.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        snap = settings.data_dir / "backups" / "_snapshot.db"
        snap.parent.mkdir(parents=True, exist_ok=True)
        src, dst = sqlite3.connect(db_path), sqlite3.connect(snap)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        z.write(snap, "atlas.db")
        snap.unlink(missing_ok=True)
        docs = settings.data_dir / "documents"
        if docs.exists():
            for f in docs.rglob("*"):
                if f.is_file():
                    z.write(f, f"documents/{f.relative_to(docs).as_posix()}")
        z.writestr("README.txt", "ATLAS backup. Restore with: python -m atlas restore <file>\n")
    salt, nonce = os.urandom(16), os.urandom(12)
    blob = MAGIC + salt + nonce + AESGCM(_key(password, salt)).encrypt(nonce, buf.getvalue(), MAGIC)
    out_dir = Path(folder) if folder else default_folder(settings)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"atlas-{datetime.now():%Y%m%d-%H%M%S}.atlasbak"
    out.write_bytes(blob)
    return out


def restore(settings: Settings, file: Path, password: str) -> Path:
    """Decrypt into data/restore/<timestamp>/ (never overwrites the live database)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    data = file.read_bytes()
    if not data.startswith(MAGIC):
        raise BackupError("Not an ATLAS backup file.")
    salt, nonce, ct = data[9:25], data[25:37], data[37:]
    try:
        plain = AESGCM(_key(password, salt)).decrypt(nonce, ct, MAGIC)
    except InvalidTag as exc:
        raise BackupError("Wrong password, or the file is damaged.") from exc
    out = settings.data_dir / "restore" / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        for name in z.namelist():
            target = (out / name).resolve()
            if out.resolve() not in target.parents and target != out.resolve():
                raise BackupError("Unsafe path in backup.")
            z.extract(name, out)
    return out


def list_encrypted(settings: Settings) -> list[dict[str, Any]]:
    d = default_folder(settings)
    if not d.exists():
        return []
    return [{"name": p.name, "folder": str(d), "size": p.stat().st_size,
             "created": datetime.fromtimestamp(p.stat().st_mtime).isoformat()}
            for p in sorted(d.glob("*.atlasbak"), key=lambda p: p.stat().st_mtime, reverse=True)]


def self_check(session: Session, settings: Settings) -> dict[str, Any]:
    from atlas import llm
    from atlas.db import utcnow
    from atlas.models import AuditEvent, JobRun
    from atlas.modules.google import oauth
    from atlas.services.backup import list_backups

    week = utcnow() - timedelta(days=7)
    failures = list(session.scalars(select(JobRun).where(JobRun.started_at >= week, JobRun.status == "error")))
    actions = session.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.ts >= week)) or 0
    errors = session.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.ts >= week, AuditEvent.result == "error")) or 0
    db_path = Path(settings.db_url.removeprefix("sqlite:///"))
    backups = list_backups(settings)
    st = llm.get_provider().status(fresh=True)
    disk = shutil.disk_usage(settings.data_dir)
    checks = [
        {"name": "Local AI", "ok": st.available and st.model_available, "detail": st.detail or f"{st.model} ready"},
        {"name": "Google", "ok": bool(oauth.status(settings).get("connected")), "detail": oauth.status(settings).get("detail", "")},
        {"name": "Automations", "ok": len(failures) == 0,
         "detail": f"{len(failures)} failed run(s) this week" + (": " + ", ".join(sorted({f.job for f in failures})) if failures else "")},
        {"name": "Nightly backup", "ok": bool(backups) and (datetime.now() - datetime.fromisoformat(backups[0]["created"])).days <= 2,
         "detail": f"last {backups[0]['created'][:16].replace('T', ' ')}" if backups else "no backups yet"},
        {"name": "Disk space", "ok": disk.free > 5 * 1024 ** 3, "detail": f"{disk.free / 1024 ** 3:,.0f} GB free"},
        {"name": "Database", "ok": True, "detail": f"{db_path.stat().st_size / 1024 ** 2:,.1f} MB" if db_path.exists() else "n/a"},
    ]
    return {"checks": checks, "healthy": all(c["ok"] for c in checks), "actions_this_week": actions, "errors_this_week": errors}
