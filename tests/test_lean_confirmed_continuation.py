"""R18 and input confirmations.

R18 (2026-11-27): a chain's next step the user accepted ("continue") is planned by code; no model reads the turn. Live:
the routing path once re-read a continuation's own words ("then run LIONESS-PANDA on it.") and refused the plan.

Repair phase 3 (2026-11-30): an approved or corrected input confirmation is data (contracts.InputConfirmation), and its
turn reuses the confirmed plan's own decision -- with the lean decider on or off, and no model call.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts import HumanMessage, TaskDecision, WorkflowPlan  # noqa: E402
from netzoo_agent_core.graph.lean_call import confirmed_steps, lean_applies  # noqa: E402

CHAIN = ("CHAIN_NEXT. NEXT_ACTION=build_priors. The user accepted the next step of the request. then run LIONESS-PANDA "
         "on it. then run PORCUPINE on it. CHAIN_STEP=2;")


def test_a_chains_next_step_is_planned_with_the_steps_after_it():
    assert confirmed_steps(CHAIN) == ["SPONGE-PRIORS", "LIONESS-PANDA", "PORCUPINE"]
    assert confirmed_steps("CHAIN_NEXT. NEXT_ACTION=run_nothing. Continue") == []


def test_the_old_confirmation_text_is_no_control_any_more():
    assert confirmed_steps("DATA_CONFIRMATION_APPROVED. PREVIOUS_ACTION=run_porcupine. Continue") == []
    assert confirmed_steps("PREVIOUS_ACTION=run_panda. Run it.") == []


def test_the_lean_path_takes_a_chains_next_step_even_mid_continuation(monkeypatch):
    monkeypatch.setenv("NETZOO_LEAN_DECIDER", "on")
    assert lean_applies({"workflow_continuation": {"action": "normalize_expression"}}, CHAIN)
    assert not lean_applies({}, "PREVIOUS_ACTION=run_panda. Run it.")
    monkeypatch.setenv("NETZOO_LEAN_DECIDER", "off")
    assert not lean_applies({}, CHAIN)


@pytest.mark.parametrize("lean", ["on", "off"])
def test_an_input_confirmation_reuses_the_confirmed_plans_decision_and_calls_no_model(monkeypatch, lean):
    from netzoo_agent_core.cli.clarification import input_confirmation
    from netzoo_agent_core.contracts import InputEvidence
    from netzoo_agent_core.graph.routing_planning import classify_task

    monkeypatch.setenv("NETZOO_LEAN_DECIDER", lean)
    decision = TaskDecision(action="run_porcupine", in_scope=True, should_execute=True, confidence=1.0, reason="r",
                            max_pathway_size=200, n_cores=8, then_action=None, output_dir="outputs/x")
    plan = WorkflowPlan(workflow="PORCUPINE", objective="o", status="needs_confirmation", decision=decision.model_dump(),
                        evidence=[InputEvidence(field="sample_network_file", status="discovered",
                                                value="/work/data/x/net.txt", reason="found")])
    confirmation = input_confirmation(plan, "y", approved=True).model_dump()

    class NoModel:
        def __getattr__(self, name):
            raise AssertionError("no model is called for an input confirmation")

    context = SimpleNamespace(lean_client=NoModel(), router_model_name="m")
    state = {"messages": [HumanMessage(content="Previous NetZoo goal: Run PORCUPINE\nUser follow-up: y")],
             "input_confirmation": confirmation}
    result = classify_task(context, state)
    again = TaskDecision.model_validate(result["decision"])
    assert again.action == "run_porcupine" and (again.max_pathway_size, again.n_cores) == (200, 8)
    assert again.sample_network_file == "/work/data/x/net.txt" and again.output_dir == "outputs/x"
