"""ROUND-10 (collab/ROUND-10-PLAN.md, shrunk after step 0): a quantity condition the request does not state is never
taken as met. Unread side-by-side candidates in context are weighed by code (live T02: "either one or two biological
samples" for LIONESS-PANDA, minimum three, is not available); an answer about whether a workflow can do it says each
unstated condition; DRAGON, GIRAFFE and COBRA state the minimum their preflight already enforces."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from test_method_conditions import _ask  # noqa: E402


ASK = "Can LIONESS-PANDA produce a TF-to-gene network per sample from these bulk RNA measurements"


def _panda():
    return _ask(ASK, ["lioness_panda.per_sample_networks"], scale="per_sample", regulator_kinds=["tf"])


@pytest.mark.parametrize("action, minimum", [("run_dragon", 3), ("run_giraffe", 2), ("run_cobra", 2)])
def test_the_contract_states_the_minimum_the_preflight_enforces(action, minimum):
    from netzoo_agent_core.policy import ProjectPolicyLoader
    from netzoo_agent_core.settings import PROJECT_ROOT
    from netzoo_agent_core.workflow_conditions import conditions_for

    spec = ProjectPolicyLoader(PROJECT_ROOT).load().workflows[action]
    assert any(item.limit == "min_samples" and item.text in spec.conventions for item in spec.input_checks)
    assert conditions_for(action).min_samples == minimum


