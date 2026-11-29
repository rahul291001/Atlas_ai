"""Command line: ``atlas serve | backup | revision <msg> | migrate``."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atlas", description="ATLAS personal AI employee")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the API (and the built UI if present)")
    s.add_argument("--reload", action="store_true")
    sub.add_parser("migrate", help="apply database migrations")
    sub.add_parser("backup", help="snapshot the database now")
    rs = sub.add_parser("restore", help="decrypt an .atlasbak backup into data/restore/")
    rs.add_argument("file")
    r = sub.add_parser("revision", help="autogenerate a migration (developers)")
    r.add_argument("message")
    args = parser.parse_args(argv)

    from atlas.config import get_settings

    settings = get_settings()
    settings.ensure_dirs()

    if args.cmd == "serve":
        import uvicorn

        if settings.host not in ("127.0.0.1", "localhost", "::1"):
            print(f"WARNING: binding to {settings.host} exposes ATLAS beyond this computer.", file=sys.stderr)
        uvicorn.run("atlas.main:create_app", factory=True, host=settings.host, port=settings.port,
                    reload=args.reload, log_level="info")
        return 0
    if args.cmd == "migrate":
        from atlas.migrate import upgrade

        upgrade(settings.db_url)
        print("database is up to date")
        return 0
    if args.cmd == "backup":
        from atlas.services.backup import backup_database

        path = backup_database(settings)
        print(path or "nothing to back up")
        return 0
    if args.cmd == "restore":
        import getpass
        from pathlib import Path

        from atlas.services import vault_backup

        out = vault_backup.restore(settings, Path(args.file), getpass.getpass("Backup password: "))
        print(f"Restored to {out}. To use it, stop ATLAS and copy atlas.db over data/atlas.db.")
        return 0
    if args.cmd == "revision":
        from atlas.migrate import revision

        revision(settings.db_url, args.message)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
