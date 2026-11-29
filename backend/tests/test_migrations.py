"""Migrations must upgrade databases that already contain data, not just empty ones."""

from __future__ import annotations

import sqlite3

from alembic import command

from atlas.migrate import alembic_config

BEFORE_EMAIL_HEADERS = "80249beeecab"  # m6 income


def test_upgrade_with_existing_rows(tmp_path):
    db = tmp_path / "old.db"
    url = f"sqlite:///{db.as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, BEFORE_EMAIL_HEADERS)
    con = sqlite3.connect(db)
    con.execute(
        "INSERT INTO emails (gmail_id, thread_id, from_name, from_addr, to_addrs, cc_addrs, subject, date, snippet, body_text, "
        "labels, message_id_header, \"references\", attachments, from_me, category, importance, is_important, urgent, needs_reply, "
        "reasons, injection_flags, summary, analysis_method, status, user_category, synced_at) VALUES "
        "('g1','t1','A','a@x','me@x','','Hi','2026-11-01 00:00:00','s','b','[]','','','[]',0,'personal',10,0,0,0,'[]','[]','',"
        "'rules','open',0,'2026-11-01 00:00:00')")
    con.commit()
    con.close()
    command.upgrade(cfg, "head")
    con = sqlite3.connect(db)
    assert con.execute("SELECT headers FROM emails WHERE gmail_id='g1'").fetchone()[0] == "{}"
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"ventures", "goals", "habits", "vault_docs", "fin_budgets", "interview_sessions"} <= tables
