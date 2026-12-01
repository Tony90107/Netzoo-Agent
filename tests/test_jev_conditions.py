"""jev-conditions-2026-10-28 (ROUND.md): a form condition stated apart from every ask, read by Jev (J01)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CheckedRequirement  # noqa: E402

J01 = ("I want to understand gene regulation during zebrafish fin regeneration: five time points, four replicates "
       "each, bulk RNA-seq. Any thoughts on how to approach it?")


def _row(quote, **attrs):
    return CheckedRequirement(quote=quote, kind="result", status="not_available", attrs=attrs)


