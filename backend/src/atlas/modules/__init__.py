"""Feature modules (email, career, finance, calendar, income).

Each module package registers its tools, rules, jobs, briefing sections and
integration status on import, and exposes an APIRouter as ``router``.
"""

from __future__ import annotations

import importlib

MODULES: list[str] = ["google", "mail", "calendar", "finance", "career", "income", "voice", "venture", "life", "vault"]


def load_all() -> None:
    for name in MODULES:
        importlib.import_module(f"atlas.modules.{name}")
    # Core orchestrator rules (tasks, memory, briefing) are always present.
    importlib.import_module("atlas.orchestrator.core_rules")


def routers() -> list:
    out = []
    for name in MODULES:
        importlib.import_module(f"atlas.modules.{name}")  # registers extra routes on the module's router first
        mod = importlib.import_module(f"atlas.modules.{name}.api")
        out.append(mod.router)
    return out
