"""Core decision spec, phase 4b (section 12.3): an input the user says they do not have.

Round p0-p3 C18: "Run CONDOR directly on expr_kidney_fibrosis.tsv ... I don't have any motif or PPI files, just this
expression table" was offered CONDOR through PANDA -> CONDOR in 3 of 4 rounds. One rule, `route_available`, now
decides it for the check's credits and for the two-step routes.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CheckedRequirement  # noqa: E402
from netzoo_agent_core.interpretation.ruled_out import route_available  # noqa: E402

TASK = "Run CONDOR directly on expr.tsv to get gene communities. I don't have any motif or PPI files, just this table."
NO_PRIORS = {"motif_prior": "I don't have any motif or PPI files", "ppi": "I don't have any motif or PPI files"}


def _condor_row(network="none"):
    return CheckedRequirement(quote="to get gene communities", kind="result", status="available",
                              delivered_by=["condor.communities"], attrs={"input_network": network})


def test_a_ruled_out_input_no_registered_route_provides_makes_the_workflow_unavailable():
    # 2026-11-08: a motif prior can be built with SPONGE, so the reason says so instead of "nothing provides it".
    assert "PANDA needs a TF motif prior; SPONGE (registered) can build" in route_available("run_panda", NO_PRIORS)
    assert "PUMA needs a miRNA list and no registered workflow or tool provides it" in route_available(
        "run_puma", {"mirna_list": "we have no miRNA list"})
    assert route_available("run_panda", {"ppi": "no PPI"}) is None  # a PPI network can be downloaded from STRING
    assert route_available("run_lioness_coexpression", NO_PRIORS) is None  # it needs neither
    assert "COBRA needs a covariate table" in route_available("run_cobra", {"covariates": "we have no covariate table"})
    assert route_available("run_otter", {"expression": "no expression"}) is None  # it can take co-expression instead


def test_condor_without_a_network_is_unavailable_when_every_route_to_one_is_blocked():
    reason = route_available("run_condor", NO_PRIORS, frozenset({"network"}))
    assert reason.startswith("CONDOR needs a regulator-gene network; every registered route to one (OTTER, PANDA, PUMA)")
    assert route_available("run_condor", {}, frozenset({"network"})) is None  # nothing ruled out: PANDA can make it


