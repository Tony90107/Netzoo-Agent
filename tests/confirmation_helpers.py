"""An input confirmation's turn as the engine and the graph run it (architecture repair phase 3), without a model:
the typed answer (`cli.clarification.input_confirmation`), the turn's message (`engine.confirmations`), the classify
node (`graph.confirmed_inputs`) and the planner."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts import HumanMessage, TaskDecision  # noqa: E402


def confirmation_turn(plan, answer: str, *, approved: bool, request: str):
    """(the turn's message, its graph state, the decision the classify node gives)."""
    from netzoo_agent_core.engine.confirmations import confirm_inputs
    from netzoo_agent_core.graph.confirmed_inputs import classify_confirmation

    engine = SimpleNamespace(pending_confirmation=None, conversation=[HumanMessage(content=request)])
    task = confirm_inputs(engine, plan, answer, approved=approved)
    state = {"messages": [HumanMessage(content=task)], "input_confirmation": engine.pending_confirmation.model_dump(),
             "token_usage": None}
    result = classify_confirmation(None, state)
    state.update(decision=result["decision"], request_requirements=result["request_requirements"])
    return task, state, TaskDecision.model_validate(result["decision"])


def replan(plan, answer: str, *, approved: bool, request: str):
    """The plan the confirmation's turn makes."""
    from netzoo_agent_core import build_workflow_plan

    task, state, decision = confirmation_turn(plan, answer, approved=approved, request=request)
    return build_workflow_plan(decision, task, requirements=state["request_requirements"],
                               input_confirmation=state["input_confirmation"])


def choice_plan(plan, assignments: dict[str, str], *, request: str, verdict: str = "user_selected"):
    """(the typed choice, the plan the graph builds from it): the wizard's or a bundle's picks for the inputs `plan`
    still missed (`cli.clarification.input_choice`), classified without a model and planned again (repair 4.2). Call
    it under the same PROJECT_ROOT patch as the plan, when the test has one."""
    from netzoo_agent_core.cli.clarification import input_choice
    from netzoo_agent_core.graph.confirmed_inputs import classify_confirmation
    from netzoo_agent_core.planning.builder import build_workflow_plan
    from run_approval import approved

    choice = input_choice(plan, assignments)
    state = {"messages": [HumanMessage(content=request)], "input_confirmation": choice.model_dump(), "token_usage": None}
    decision = TaskDecision.model_validate(classify_confirmation(None, state)["decision"])
    return choice, build_workflow_plan(approved(decision, request, verdict), request,
                                       input_confirmation=choice.model_dump())
