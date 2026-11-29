"""Voice endpoints: transcribe, speak, converse, mission briefing, voice settings."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from atlas.api.deps import Session, SessionDep, Settings, SettingsDep, user_audit
from atlas.modules.voice import engine, persona
from atlas.orchestrator import engine as orchestrator
from atlas.services import memory as mem

router = APIRouter(prefix="/api/voice", tags=["voice"])

PREFS = {
    "voice": ("voice_name", engine.DEFAULT_VOICE),
    "speak_replies": ("voice_speak_replies", "true"),
    "speak_alerts": ("voice_speak_alerts", "true"),
    "morning_briefing": ("voice_morning_briefing", "true"),
    "rate": ("voice_rate", "1.0"),
}


def prefs(session: Session) -> dict:
    out = {}
    for k, (key, default) in PREFS.items():
        v = mem.get_value(session, "preference", key) or default
        out[k] = v if k in ("voice", "rate") else v == "true"
    return out


@router.get("/status")
def status(session: Session = SessionDep):
    return {"voices": engine.available_voices(), "stt_model": engine.STT_MODEL, "prefs": prefs(session)}


class PrefsIn(BaseModel):
    voice: str | None = None
    speak_replies: bool | None = None
    speak_alerts: bool | None = None
    morning_briefing: bool | None = None
    rate: float | None = Field(default=None, ge=0.6, le=1.6)


@router.put("/prefs")
def set_prefs(body: PrefsIn, session: Session = SessionDep):
    for k, v in body.model_dump(exclude_none=True).items():
        if k == "voice" and v not in engine.VOICES:
            raise HTTPException(400, "unknown voice")
        val = str(v).lower() if isinstance(v, bool) else str(v)
        mem.remember(session, kind="preference", key=PREFS[k][0], value=val, source="settings")
    return prefs(session)


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=6000)
    voice: str | None = None


@router.post("/speak")
def speak(body: SpeakIn, session: Session = SessionDep):
    try:
        wav = engine.speak(body.text, body.voice or prefs(session)["voice"])
    except engine.VoiceError as exc:
        raise HTTPException(503, str(exc))
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/transcribe")
async def transcribe(file: UploadFile = File(...)):
    data = await file.read(25 * 1024 * 1024 + 1)
    try:
        text = engine.transcribe(data)
    except engine.VoiceError as exc:
        raise HTTPException(400, str(exc))
    return {"text": text}


@router.post("/converse")
async def converse(file: UploadFile = File(...), conversation_id: int | None = None,
                   session: Session = SessionDep, settings: Settings = SettingsDep):
    """Speech in -> assistant -> reply text (+ speakable version). Audio is fetched separately via /speak."""
    data = await file.read(25 * 1024 * 1024 + 1)
    try:
        text = engine.transcribe(data)
    except engine.VoiceError as exc:
        raise HTTPException(400, str(exc))
    if not text:
        return {"heard": "", "reply": "", "speech": "Sorry, I didn't catch that.", "conversation_id": conversation_id}
    turn = orchestrator.handle(session, settings, text, conversation_id)
    return {"heard": text, "reply": turn.reply, "speech": persona.short_reply(session, turn.reply),
            "conversation_id": turn.conversation_id, "planner": turn.planner, "steps": turn.steps}


@router.get("/mission")
def mission(session: Session = SessionDep):
    m = persona.mission(session)
    return {**m, "script": persona.spoken_script(session, m), "name": persona.user_name(session)}


@router.get("/brief-text")
def brief_text(session: Session = SessionDep):
    user_audit(session, "spoken_briefing", "green", "Prepared spoken briefing")
    return persona.spoken_script(session)
