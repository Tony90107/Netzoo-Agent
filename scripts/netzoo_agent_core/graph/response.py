"""The reply node: the core call's view, or a DO's plan state (architecture repair stage 2, 2026-11-30)."""

from __future__ import annotations

from workflow_registry import LOCAL_EXECUTION_ACTIONS
from ..contracts import AgentState, EvaluationResult, PlanEvaluationResult, TaskDecision, ToolExecutionResult, _trace, WorkflowPlan
from ..evaluation import (
    render_execution_response,
    render_needs_input_response,
    render_plan_rejection_response,
    render_input_confirmation_response,
    render_preference_confirmation_response,
)
from ..interpretation.core_views import core_view
from .context import _GraphContext, record_core_view
from ..contracts import AIMessage

__all__: list[str] = []


def _reply(content: str, kind: str) -> dict:
    """One deterministic reply, tagged with the renderer that wrote it.

    The tag is what a reply card is built from (``reply_cards``); the text is
    exactly the renderer's, so the conversation, the next turn's context and
    every pinned reply are unchanged.
    """
    return {"messages": [AIMessage(content=content)], "reply_kind": kind}


def respond(context: _GraphContext, state: AgentState) -> dict:
    """The turn's reply. A call that is not DO is answered by its one view (`core_view`: the lean decider's reply, or
    a continued turn's CLARIFY or DECLINE); a DO by its plan's state below, then the lean decider's plan notes.

    Architecture repair stage 2 (2026-11-30): the older guidance renderers (per-reading routes, scientific guidance,
    research choices, concept answers, the capability check's paragraphs) and the response model answered turns the
    older routing path read; no turn reaches them since the lean decider reads every request (traces from
    2026-11-20 on: a DO was answered only as execution, needs_input, input_confirmation or plan_rejected)."""
    if (whole := core_view(context, state, _reply)) is not None:
        return record_core_view(context, state, whole)
    from ..interpretation.lean_view import with_lean_notes  # lean decider: a DO's plan details

    return record_core_view(context, state, with_lean_notes(_respond(state), state, _reply))


def _respond(state: AgentState) -> dict:
    decision = TaskDecision.model_validate(state["decision"])
    plan = WorkflowPlan.model_validate(state["plan"])
    plan_evaluation = (PlanEvaluationResult.model_validate(state["plan_evaluation"])
                       if state.get("plan_evaluation") else None)
    structured_results = [ToolExecutionResult.model_validate(item) for item in state.get("tool_results", [])]
    evaluation = EvaluationResult.model_validate(state["evaluation"]) if state.get("evaluation") else None
    if plan.status == "needs_input":
        return _reply(render_needs_input_response(plan), "needs_input")
    if plan.status == "needs_confirmation":
        if not plan.preference_proposals:
            return _reply(render_input_confirmation_response(plan), "input_confirmation")
        return _reply(render_preference_confirmation_response(plan), "preference_confirmation")
    if plan_evaluation and plan_evaluation.status == "rejected":
        _trace("done", "The Plan Evaluator blocked execution")
        return _reply(render_plan_rejection_response(plan_evaluation), "plan_rejected")
    if decision.action in LOCAL_EXECUTION_ACTIONS and structured_results:
        _trace("done", "This workflow turn has finished")
        return _reply(render_execution_response(plan, structured_results, evaluation), "execution")
    # Nothing ran and the plan did not stop: said as it is, never written by a model.
    _trace("done", "This workflow turn has finished")
    return _reply("Nothing was run this turn. No files were inspected and no analysis ran.", "nothing_ran")
