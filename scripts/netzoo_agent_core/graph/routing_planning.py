"""Task-classification and workflow-planning graph nodes."""

from __future__ import annotations

from ..contracts import (
    AgentState,
    TaskDecision,
    UserProfile,
    _trace,
    _ui_text,
)
from ..llm import latest_user_message, latest_user_task
from ..planning import build_workflow_plan, render_plan
from .context import _GraphContext, record_event
from .planning_mapper import PlanningMapper

__all__: list[str] = []


def classify_task(context: _GraphContext, state: AgentState) -> dict:
    """The turn's decision (architecture repair 4.4, 2026-11-30): an input confirmation or a workflow the user picked
    is planned by code from typed state; every other turn is the lean decider's. The older routing stack (router
    invocation, semantic interpretation, capability check, Jev layers) is gone; tag pre-legacy-removal keeps it."""
    _trace("intent", "Interpreting the request and capability boundaries")
    user_task = latest_user_task(state["messages"])
    if state.get("input_confirmation"):  # repair phase 3: the confirmed plan's own decision, read by no model
        from .confirmed_inputs import classify_confirmation

        return classify_confirmation(context, state)
    from .continued_turns import classify_continuation, direct_continuation

    if direct_continuation(state):  # repair 4.2: "/execute" or "continue" to the user's picked workflow, by code
        return classify_continuation(context, state, user_task)
    from .lean_call import classify_lean

    return classify_lean(context, state, user_task)


def plan_task(context: _GraphContext, state: AgentState) -> dict:
    user_task = latest_user_message(state["messages"])
    decision = TaskDecision.model_validate(state["decision"])
    mapper = (
        PlanningMapper(context.input_content_mapper, context, state)
        if context.input_content_mapper is not None else None
    )
    plan = build_workflow_plan(
        decision,
        user_task,
        profile=state.get("profile"),
        retrieved_episodes=state.get("retrieved_episodes", []),
        project_policy=state.get("project_policy"),
        requirements=state.get("request_requirements"),
        content_mapper=mapper,
        input_confirmation=state.get("input_confirmation"),
    )
    profile = UserProfile.model_validate(state.get("profile"))
    pending_preferences = context.profile_store.pending(
        profile, decision.preference_updates
    )
    if "PREFERENCE_CONFIRMATION_REJECTED" in user_task:
        pending_preferences = []
    if pending_preferences:
        plan.status = "needs_confirmation"
        plan.preference_proposals = pending_preferences
        plan.question = _ui_text("Confirm whether these preferences should be saved.")
        plan.steps = []
    _trace("plan", f"Planner: {plan.workflow} / {plan.status}", render_plan(plan))
    if plan.status == "needs_input":
        _trace("input", "The Planner requires additional input", plan.question)
    elif plan.status == "needs_confirmation":
        _trace("input", "The Planner requires confirmation", plan.question)
    record_event(
        context,
        state,
        "plan.created",
        "plan",
        {
            "workflow": plan.workflow,
            "objective": plan.objective,
            "status": plan.status,
            "steps": [step.model_dump() for step in plan.steps],
            "missing_inputs": plan.missing_inputs,
            "evidence": [item.model_dump() for item in plan.evidence],
            "policy_hash": plan.policy_hash,
        },
    )
    return {
        "plan": plan.model_dump(),
        "decision": plan.decision,
        "token_usage": mapper.usage.model_dump() if mapper is not None else state.get("token_usage", {}),
        "budget_warnings": mapper.budget_warnings if mapper is not None else state.get("budget_warnings", []),
        "current_step": 0,
        "tool_results": [],
        "replan_count": 0,
    }
