"""Log 320: what a request needs beyond the registry, and what to expect before a run.

TEST_PROMPTS (2026-10-03) Tests 4, 7, 8 and 9 asked for single-cell networks,
a chromatin-filtered prior, a comparison of two networks' modules and a
convex guarantee; the replies answered with registered workflows alone.
Tests 2, 3 and 10 were not told what CONDOR's input needs or what LIONESS
costs. These pin the notes, their triggers and where they appear.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.interpretation.outside_steps import outside_steps  # noqa: E402
from netzoo_agent_core.interpretation.practical_notes import practical_notes  # noqa: E402

PROMPTS = json.loads((ROOT / "tests" / "fixtures" / "logs" / "test10-2026-10-03" / "prompts.json").read_text())
TIE = ["run_panda", "run_lioness_panda", "run_otter", "run_giraffe"]


def _keys(made: TaskDecision, task: str) -> list[str]:
    return [step.key for step in outside_steps(made, task)]


def test_lioness_cost_quotes_the_users_own_count():
    note = practical_notes("run_lioness_panda", PROMPTS["test10"])[0]
    assert "N samples take N+1 PANDA runs" in note and "(for your 90 patients, 91 PANDA runs)" in note
    assert "{runs}" not in practical_notes("run_lioness_puma", "Each patient's network, please.")[0]
    assert practical_notes("run_lioness_panda", PROMPTS["test10"], short=True) == [
        "Cost: N samples take N+1 PANDA runs (for your 90 patients, 91 PANDA runs)."]


