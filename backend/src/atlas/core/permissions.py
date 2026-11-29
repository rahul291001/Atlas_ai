"""Permission levels for everything ATLAS can do.

GREEN  - autonomous: read, analyse, research, report, create internal tasks.
AMBER  - controlled: creates or changes internal records/drafts. Runs without
         a prompt but is always audited and is reversible or reviewable.
RED    - explicit approval: anything that leaves the machine, costs money,
         commits the user or cannot be undone. Never runs without an Approval
         row in status ``approved`` that matches the exact tool and arguments.

The level is a property of the *tool*, enforced in the backend gateway, so no
prompt, email, web page or model output can change it.
"""

from __future__ import annotations

from enum import StrEnum


class Level(StrEnum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


LEVEL_DESCRIPTIONS = {
    Level.GREEN: "Autonomous: reads, analyses and reports. Runs immediately.",
    Level.AMBER: "Controlled: creates or edits internal records and drafts. Runs and is logged for review.",
    Level.RED: "Explicit approval: external, financial or irreversible. Waits for your approval.",
}

# Actions that must never be automated, whatever the tool says. Listed so the
# guarantee is visible and testable; no tool with these names is ever registered.
FORBIDDEN_ACTIONS = frozenset(
    {
        "make_payment",
        "transfer_money",
        "make_purchase",
        "sign_agreement",
    }
)
