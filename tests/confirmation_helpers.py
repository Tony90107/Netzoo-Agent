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
