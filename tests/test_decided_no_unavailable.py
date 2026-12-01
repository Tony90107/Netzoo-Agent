"""decided-no-unavailable-2026-10-29: a decided core call is never shown as "Semantic routing unavailable"."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402


def _fallback(core=None):
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.0, reason="r",
                        capability_match_status="fallback", core=core)


