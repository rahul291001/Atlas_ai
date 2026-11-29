"""SQLite online backups with retention."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from atlas.config import Settings


def backup_database(settings: Settings) -> Path | None:
    url = settings.db_url
    if not url.startswith("sqlite:///") or ":memory:" in url:
        return None
    src_path = Path(url.removeprefix("sqlite:///"))
    if not src_path.exists():
        return None
    dest_dir = settings.data_dir / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"atlas-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(src_path)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)  # consistent snapshot even while the app is writing
    finally:
        dst.close()
        src.close()
    _prune(dest_dir, settings.backup_keep)
    return dest


def _prune(dest_dir: Path, keep: int) -> None:
    files = sorted(dest_dir.glob("atlas-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        old.unlink(missing_ok=True)


def list_backups(settings: Settings) -> list[dict]:
    d = settings.data_dir / "backups"
    if not d.exists():
        return []
    return [
        {"name": p.name, "size": p.stat().st_size, "created": datetime.fromtimestamp(p.stat().st_mtime).isoformat()}
        for p in sorted(d.glob("atlas-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    ]
