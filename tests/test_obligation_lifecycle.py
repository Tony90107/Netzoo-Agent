"""Harness repair P1 (spec 2026-10-23, sections 5.2 and 7.1): no fact the turn needs leaves it unasked and unqueued.

Until P1 a checked fact agent that kept any question lifted every fixed-dimension wait: its row was credited as if the
favourable answer were given, or made not available when it delivered nothing, and a third valid question was
rejected. P0 fixtures F02-F05 (docs/research-log/harness-repair-2026-10-23).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))



SAMBAR_TASK = ("Run SAMBAR on brca_variant_matrix.csv for our 80 tumours. I can't tell whether those are somatic calls "
               "or germline variants.")
SAMBAR_UNSURE = "I can't tell whether those are somatic calls or germline variants"


def _ledger(core):
    return [(o["source"], o["status"], o["asked_as"]) for o in core.evidence["obligations"]]


def _span_key(source, what, task, quote):
    start = task.index(quote)
    return f"{source}:{what}@{start}-{start + len(quote)}"


