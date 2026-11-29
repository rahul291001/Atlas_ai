"""Health, status, settings, capabilities, backups and the overview dashboard."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from atlas import __version__, llm
from atlas.api.activity import audit_to_dict
from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.core.permissions import LEVEL_DESCRIPTIONS
from atlas.models import AuditEvent
from atlas.services import backup, memory as memory_svc, scheduler
from atlas.services.briefing import build_briefing, counts
from atlas.tools.base import all_tools

router = APIRouter(prefix="/api", tags=["system"])

# Integration status providers registered by modules: name -> fn(session, settings) -> dict
INTEGRATIONS: dict[str, callable] = {}


def register_integration(name: str):
    def deco(fn):
        INTEGRATIONS[name] = fn
        return fn

    return deco


@router.get("/health")
def health():
    return {"ok": True, "version": __version__}


def _llm_status() -> dict:
    st = llm.get_provider().status()
    return {"provider": st.provider, "available": st.available, "model": st.model,
            "model_available": st.model_available, "models": st.models, "detail": st.detail}


@router.get("/status")
def status(session: Session = SessionDep, settings: Settings = SettingsDep):
    integrations = {}
    for name, fn in INTEGRATIONS.items():
        try:
            integrations[name] = fn(session, settings)
        except Exception as exc:
            integrations[name] = {"connected": False, "detail": f"error: {exc}"}
    w = scheduler.get_worker()
    return {
        "version": __version__,
        "llm": _llm_status(),
        "worker": {"running": bool(w and w.running)},
        "integrations": integrations,
        "locale": {"timezone": settings.timezone, "currency": settings.currency, "date_order": settings.date_order},
        **counts(session),
    }


@router.get("/overview")
def overview(session: Session = SessionDep):
    briefing = build_briefing(session)
    recent = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(12))
    return {"briefing": briefing, "recent_activity": [audit_to_dict(e) for e in recent], **counts(session)}


@router.get("/capabilities")
def capabilities():
    return {
        "levels": {str(k): v for k, v in LEVEL_DESCRIPTIONS.items()},
        "tools": [{"name": t.name, "module": t.module, "level": t.level, "description": t.description}
                  for t in all_tools()],
    }


class LLMSettings(BaseModel):
    model: str = Field(min_length=1, max_length=120)


@router.get("/settings/llm")
def get_llm():
    return _llm_status()


@router.put("/settings/llm")
def set_llm(body: LLMSettings, session: Session = SessionDep):
    st = llm.get_provider().status(fresh=True) if hasattr(llm.get_provider(), "status") else None
    if st and st.available and st.models and body.model not in st.models and f"{body.model}:latest" not in st.models:
        raise HTTPException(400, f"model {body.model} is not installed. Installed: {', '.join(st.models)}")
    llm.set_model(body.model)
    memory_svc.remember(session, kind="preference", key="llm_model", value=body.model, source="settings")
    user_audit(session, "set_llm_model", "amber", f"LLM model set to {body.model}")
    return _llm_status()


@router.get("/backups")
def backups(settings: Settings = SettingsDep):
    return backup.list_backups(settings)


@router.post("/backups", status_code=201)
def make_backup(session: Session = SessionDep, settings: Settings = SettingsDep):
    path = backup.backup_database(settings)
    if path is None:
        raise HTTPException(400, "database is not a local SQLite file")
    user_audit(session, "backup_database", "green", f"Backup {path.name}")
    return {"name": path.name}


class EncryptedBackup(BaseModel):
    password: str = Field(min_length=10, max_length=200)
    folder: str | None = Field(default=None, max_length=500)


@router.post("/backups/encrypted", status_code=201)
def encrypted_backup(body: EncryptedBackup, session: Session = SessionDep, settings: Settings = SettingsDep):
    from atlas.services import vault_backup

    try:
        path = vault_backup.create(settings, body.password, body.folder)
    except vault_backup.BackupError as exc:
        raise HTTPException(400, str(exc))
    user_audit(session, "encrypted_backup", "green", f"Encrypted backup written to {path.parent}")
    return {"file": str(path)}


@router.get("/backups/encrypted")
def encrypted_backups(settings: Settings = SettingsDep):
    from atlas.services import vault_backup

    return {"folder": str(vault_backup.default_folder(settings)), "items": vault_backup.list_encrypted(settings)}


@router.get("/health/self-check")
def self_check(session: Session = SessionDep, settings: Settings = SettingsDep):
    from atlas.services import vault_backup

    return vault_backup.self_check(session, settings)
