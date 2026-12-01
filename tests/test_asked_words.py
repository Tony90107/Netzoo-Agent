"""A "which tool do I need" sentence is weighed by its result, and a confirmed result is never declined (2026-11-12)."""

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402

GOAL = "if i want to get sample specific mi-rna regulator network,what tools do i need ?"


def _state(value="yes", goal=GOAL):
    return {"task_state": {"goal": goal, "facts": [
        {"what": "jev_link:LIONESS-PUMA", "value": value, "answer_quote": "Yes, I mean LIONESS-PUMA's result."}]}}


def _context(events):
    return SimpleNamespace(recorder=SimpleNamespace(append=lambda run, kind, node, payload: events.append((kind, payload))))


def _check(status, delivered):
    return CapabilityCheck(goal="purpose_only", goal_quote=GOAL, requirements=[
        CheckedRequirement(quote=GOAL, kind="result", status=status, delivered_by=delivered)])


# 2026-11-12 (cross-workflow round X05, X06): two more ways a supported "which tool" question was refused.
WORDS = "a partial correlation network between two omics layers"
SHARED = [(WORDS, "DRAGON", "one two-layer network"), (WORDS, "LIONESS-DRAGON", "one network per sample"),
          ("p-values for each edge", "DRAGON", "edge p-values")]


