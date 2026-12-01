"""jev-answers-2026-10-27 (ROUND.md): natural answers to form questions read by Jev and bound in code; one question
per doubted form."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "not_stated", "regulator_kinds": [],
         "needs_sign": False, "input_network": "none", "group_membership": "not_about_groups",
         "time_model": "not_dynamic", "spatial": "not_spatial", "asked_as": "request"}
TASK = ("Please run SAMBAR on our tumors to get subtypes, trying 2 to 4 clusters. "
        "I also want SAMBAR subtypes for the validation tumors.")
FIRST = "Please run SAMBAR on our tumors to get subtypes, trying 2 to 4 clusters."
SECOND = "I also want SAMBAR subtypes for the validation tumors."


