"""couldn't-match-2026-11-18: a refusal names the nearest of the six main workflows, built in code."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402
from netzoo_agent_core.interpretation import nearest_workflows as nw  # noqa: E402

ASKED = "I need a separate network of which transcription factors control which genes, and how strongly."


def check(linked):
    return CapabilityCheck(requirements=[CheckedRequirement(quote=ASKED, kind="result", status="not_available")],
                           full_gap=True, linked=linked)


def decision(linked=None, inputs=()):
    return SimpleNamespace(capability_check=check(linked or {}), guidance_input_artifacts=list(inputs),
                           outcome_hypotheses=[])




def test_a_linked_workflow_outside_the_six_is_not_named():
    assert nw.nearest_line(decision({ASKED: ["dragon.two_layer_network"]})) == ""




def test_nothing_found_says_nothing():
    assert nw.nearest_line(decision()) == "" and nw.nearest_line(None) == ""




def test_a_near_miss_entry_names_no_nearest_workflow():
    assert nw.nearest_line(decision({ASKED: ["panda.no_sign"]})) == ""
