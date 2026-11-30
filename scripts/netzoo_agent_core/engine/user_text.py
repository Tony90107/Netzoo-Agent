"""What the user types is only the user's words (architecture repair 1.3, 2026-11-30).

Turns pass some state between them as typed control words inside the task text ("DATA_CONFIRMATION_APPROVED.
PREVIOUS_ACTION=run_lioness_panda.", "CHAIN_NEXT. NEXT_ACTION=build_priors.", "Previous NetZoo goal: ..."), which code
reads back (`graph.lean_call.confirmed_steps`, `engine.recheck`, `cli.follow_up`). A user who typed those words was
read as an approved plan: no model read the request and no contract rule ran. Every message and --task text from the
user passes through `user_words` first, which breaks those control words apart so no reader can take them as its own;
the words stay readable for the model. Buttons send plain answers ("yes", "continue"), never control words.
"""

from __future__ import annotations

import re

__all__ = ["user_words"]

_CONTROL = re.compile(
    r"\b(?:PREVIOUS_ACTION|NEXT_ACTION|CHAIN_NEXT|CHAIN_STEP|SELECTED_FIELD|SELECTED_BUNDLE_ID|DEFAULTED_FIELD|"
    r"CARRIED_DISCOVERED_FIELD|DATA_CONFIRMATION_(?:APPROVED|CORRECTED)|CONFIRMED_[A-Za-z_]+|CORRECTED_INPUT_[A-Za-z_]+|"
    r"PREFERENCE_CONFIRMATION_[A-Z_]+)\b"
    r"|Previous NetZoo goal:|User follow-up:")


def user_words(text: str) -> str:
    """The text, stripped, with every control word written apart ("PREVIOUS_ACTION=" -> "PREVIOUS ACTION=")."""
    return _CONTROL.sub(lambda found: found.group(0).replace("_", " ").replace(":", " -"), (text or "").strip())
