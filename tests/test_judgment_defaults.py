"""Closed-menu judgment phase 0: the defaults table stays consistent with the capability sheet."""

from __future__ import annotations

import sys
from pathlib import Path



sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.capability_sheet import sheet_entries  # noqa: E402

WORKFLOWS = Path(__file__).parents[1] / "workflows"


# Spec section 3.9: the dimensions are complete (C1-C3) and none is idle (C4).

def _attributes(table, key):
    item = sheet_entries()[key]
    return {
        "artifact": table.by_entry[key], "granularity": item.granularity, "regulators": item.regulators,
        "signed": item.signed, "layers": item.layers, "input_network": item.input_network, "groups": item.groups,
        "compared": table.artifacts["comparison"].of.get(key),
        "data_units": item.data_units,  # 2026-11-08: SCORPION (single cells) against the bulk workflows
    }


# Interpretation choices (user decision 2026-10-19; hybrid spec 4): code reads them, the reader never does.


