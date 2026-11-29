"""ATLAS voice: local speech recognition and a neural voice, plus the spoken mission briefing."""

import os

from atlas.modules.voice import engine

if os.environ.get("ATLAS_VOICE_WARMUP", "true").lower() == "true":
    engine.warm_up()
