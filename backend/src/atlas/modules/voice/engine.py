"""Local speech: faster-whisper (speech-to-text) and Piper (neural text-to-speech).

Both run on this computer; audio never leaves it. Models load lazily and are
cached for the life of the process.
"""

from __future__ import annotations

import io
import re
import threading
import wave
from pathlib import Path

from atlas.config import PROJECT_ROOT

MODELS_DIR = PROJECT_ROOT / "runtime" / "voice" / "models"
VOICES = {
    "alan": ("en_GB-alan-medium", "British male - calm, precise (default)"),
    "northern": ("en_GB-northern_english_male-medium", "Northern English male - warm"),
    "ryan": ("en_US-ryan-high", "American male - crisp, high quality"),
}
DEFAULT_VOICE = "alan"
STT_MODEL = "small.en"

_lock = threading.Lock()
_voices: dict[str, object] = {}
_stt = None


class VoiceError(RuntimeError):
    pass


def available_voices() -> list[dict]:
    return [{"id": k, "label": v[1], "installed": (MODELS_DIR / f"{v[0]}.onnx").exists()} for k, v in VOICES.items()]


def _voice(name: str):
    key = name if name in VOICES else DEFAULT_VOICE
    with _lock:
        if key not in _voices:
            path = MODELS_DIR / f"{VOICES[key][0]}.onnx"
            if not path.exists():
                raise VoiceError(f"Voice model {path.name} is not installed in runtime/voice/models.")
            from piper import PiperVoice

            _voices[key] = PiperVoice.load(str(path))
        return _voices[key]


def speak(text: str, voice: str = DEFAULT_VOICE) -> bytes:
    """Synthesize speech; returns WAV bytes."""
    text = speakable(text)
    if not text:
        raise VoiceError("Nothing to say.")
    v = _voice(voice)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        v.synthesize_wav(text, wf)  # type: ignore[attr-defined]
    return buf.getvalue()


def _stt_model():
    global _stt
    with _lock:
        if _stt is None:
            from faster_whisper import WhisperModel

            _stt = WhisperModel(STT_MODEL, device="cpu", compute_type="int8", cpu_threads=8)
        return _stt


def decode_audio(data: bytes):
    """Any browser recording (webm/opus, ogg, wav) -> 16 kHz mono float32."""
    import av
    import numpy as np

    out = []
    try:
        with av.open(io.BytesIO(data)) as c:
            rs = av.AudioResampler(format="flt", layout="mono", rate=16000)
            for frame in c.decode(audio=0):
                out.extend(r.to_ndarray().reshape(-1) for r in rs.resample(frame))
            out.extend(r.to_ndarray().reshape(-1) for r in rs.resample(None))
    except Exception as exc:
        raise VoiceError(f"Couldn't read the recording ({type(exc).__name__}).") from exc
    if not out:
        raise VoiceError("The recording was empty.")
    return np.concatenate(out).astype(np.float32)


def transcribe(data: bytes) -> str:
    if len(data) > 25 * 1024 * 1024:
        raise VoiceError("Recording is too long.")
    audio = decode_audio(data)
    if len(audio) < 16000 * 0.3:
        return ""
    segments, _info = _stt_model().transcribe(
        audio, beam_size=1, vad_filter=True, language="en",
        initial_prompt="ATLAS, Lucifer, Gmail, CommBank, Adzuna, Entra ID, SOC analyst, freelance, invoice.")
    return " ".join(s.text.strip() for s in segments).strip()


def warm_up() -> None:
    """Load models in the background so the first conversation is instant."""
    def run():
        try:
            _voice(DEFAULT_VOICE)
            _stt_model()
        except Exception:
            pass

    threading.Thread(target=run, name="voice-warmup", daemon=True).start()


# ------------------------------------------------------------------ text for speech

_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⬀-⯿️]")


def speakable(text: str, limit: int = 1500) -> str:
    """Strip markdown, symbols and IDs so the voice reads naturally."""
    t = text or ""
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"\(\s*#\d+\s*\)", " ", t)  # "(#12)" references read badly; drop them
    t = re.sub(r"#(\d+)", r"number \1", t)  # before '#' is stripped as markdown
    t = re.sub(r"[*_`#>|]+", " ", t)
    t = _EMOJI.sub(" ", t)
    t = t.replace("⏸", "").replace("✗", "Problem:").replace("⚠", "Note:").replace("→", " to ").replace("–", " to ")
    t = re.sub(r"\$(\d[\d,]*)\.(\d{2})\b", _spoken_money, t)
    t = re.sub(r"\$(\d[\d,]*)", r"\1 dollars", t)
    t = re.sub(r"(\d)%", r"\1 percent", t)
    t = re.sub(r"\b(20\d\d)-(\d\d)-(\d\d)\b", lambda m: _spoken_date(m.group(0)), t)
    t = re.sub(r"\bAUD\b", "Australian dollars", t)
    t = re.sub(r"\s*\n\s*[-•]\s*", ". ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        cut = t[:limit]
        t = cut[: cut.rfind(". ") + 1] or cut
    return t


def _spoken_money(m: re.Match) -> str:
    """$1,334.06 -> '1,334 dollars'; $4.50 -> '4 dollars 50'. Exact cents only matter for small sums."""
    whole = int(m.group(1).replace(",", ""))
    cents = int(m.group(2))
    if whole >= 20:
        return f"{round(whole + cents / 100):,} dollars"
    return f"{whole} dollars" + (f" {cents}" if cents else "")


def _spoken_date(iso: str) -> str:
    from datetime import date

    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d:%B}"


def voices_dir() -> Path:
    return MODELS_DIR
