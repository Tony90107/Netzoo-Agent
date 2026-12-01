"""G6 (feasibility eval F23, F25): a result a typed attribute rules out says why, from the capability sheet."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CheckedRequirement  # noqa: E402

PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "not_stated", "regulator_kinds": [], "needs_sign": False,
         "input_network": "none", "group_membership": "not_about_groups", "time_model": "not_dynamic",
         "spatial": "not_spatial"}


def _gap(quote="the result", **attrs):
    return CheckedRequirement(quote=quote, kind="result", status="not_available", attrs={**PLAIN, **attrs},
                              blank=True)


