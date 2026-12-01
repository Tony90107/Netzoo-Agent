"""ROUND-09 (collab/ROUND-09-PLAN.md): a sample count given as candidates is weighed even when the reading scoped it
to no asked result, and the fact agent cannot ask about words whose candidates code already weighed.

Live attempt-03 (gpt-4o-mini check): T03 "either 2 or 14 samples" and T01 "either nine or seventeen patients" were
read as unknown sample counts with `applies_to` [] and dropped, so 2-or-14 planned a LIONESS-PANDA run and
9-or-17 asked "Do you have at least three expression samples?" -- a question both candidates answer yes.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))



ASK = "Build a TF-to-gene network for each sample"


def _waiting(quote, unknown, outcomes, notes=None):
    from netzoo_agent_core.contracts.capability_check import CheckedRequirement

    return CheckedRequirement(quote=quote, kind="result", status="needs_fact", depends_on="sample_count", by_code=True,
                              unknown_quote=unknown, outcomes=outcomes, outcome_notes=notes or {},
                              delivered_by=[k for keys in outcomes.values() for k in keys])


