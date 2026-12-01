"""A bare command naming a registered workflow is asking for that workflow's own results (10-13b F40, F46).

"請跑 PANDA" and "請跑 CONDOR" name no result, so the second opinion could only answer all/part/none and answered none:
the user's own workflow was refused. "named" says the words only ask to run or use the workflow itself.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402

PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "not_stated", "regulator_kinds": [], "needs_sign": False,
         "input_network": "none", "group_membership": "not_about_groups", "time_model": "not_dynamic",
         "spatial": "not_spatial"}


def _gap(quote, **attrs):
    return CapabilityCheck(requirements=[CheckedRequirement(
        quote=quote, kind="result", status="not_available", blank=True, attrs={**PLAIN, **attrs})], full_gap=True)


