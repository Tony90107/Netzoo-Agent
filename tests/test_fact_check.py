"""Core decision spec, phase 2: the fact agent's proposals held to R1-R6, and the ASK they make.

Round p0/p1: asking was 3/15 and 2/15, every asked fact one of the 11 fixed dimensions. The agent may propose any
fact the user shows they are unsure of; code keeps it only with the user's words, the contract's words, and two
different outcomes.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import pytest  # noqa: E402

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402
from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

TASK = ("Run BONOBO on lesions.tsv for my 9 biopsies. The matrix was mean-centered, but I can't tell whether the "
        "values were log-transformed before centering.")
UNSURE = "I can't tell whether the values were log-transformed before centering"
CONTRACT = "The agent requires the caller to declare log_transformed=true"


@pytest.fixture(scope="module")
def policy():
    return ProjectPolicyLoader(Path(__file__).parents[1]).load()


def _decision(action="no_tool", stated=(), uncertain=(UNSURE,), **extra):
    check = CapabilityCheck(requirements=[CheckedRequirement(
        quote="Run BONOBO on lesions.tsv for my 9 biopsies", kind="result", status="available",
        delivered_by=["bonobo.per_sample_networks"])], stated_quotes=list(stated), uncertain_quotes=list(uncertain))
    return TaskDecision(action=action, in_scope=True, should_execute=action != "no_tool", confidence=0.9, reason="r",
                        capability_check=check, matched_actions=["run_bonobo"], **extra)


def _condor_waiting():
    return CapabilityCheck(requirements=[CheckedRequirement(
        quote="Run CONDOR on net.tsv", kind="result", status="needs_fact", depends_on="input_network",
        unknown_quote="I can't recall", outcomes={"regulator_gene": ["condor.communities"], "gene_gene": []},
        delivered_by=["condor.communities"])])


def test_the_contract_quotes_input_checks_must_be_the_contracts_own_words(policy, tmp_path):
    from netzoo_agent_core.policy import ProjectPolicyError, ProjectPolicyLoader as Loader

    source = (Path(__file__).parents[1] / "workflows" / "bonobo.yaml").read_text()
    bad = tmp_path / "bonobo.yaml"
    bad.write_text(source.replace('text: "at least three total samples"', 'text: "at least four total samples"'))
    with pytest.raises(ProjectPolicyError, match="input_checks"):
        Loader._load_workflow_spec(bad)


# Phase 5c (spec 13.4) R7: a wanted result the user is unsure of is a fact only with two options named.

RESULT_TASK = ("Run BONOBO on lesions.tsv for my 9 biopsies. I'm not sure whether I need one network per biopsy or "
               "one network for all biopsies together.")
RESULT_UNSURE = "I'm not sure whether I need one network per biopsy or one network for all biopsies together"
OPEN_TASK = "Run BONOBO on lesions.tsv for my 9 biopsies. Honestly I don't know what kind of network they expect."
OPEN_UNSURE = "Honestly I don't know what kind of network they expect"


