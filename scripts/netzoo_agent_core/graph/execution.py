"""Plan evaluation, tool execution, result evaluation, and recovery nodes."""

from __future__ import annotations

from datetime import datetime

from workflow_registry import RUN_ACTIONS

from ..contracts import (
    AgentState,
    EXECUTE_TOOLS,
    EvaluationResult,
    MAX_RECOVERY_ATTEMPTS,
    PlanEvaluationResult,
    TaskDecision,
    WorkflowPlan,
    _trace,
)
from ..llm import latest_user_message
from ..evaluation import (
    evaluate_step_result,
    evaluate_workflow_plan,
    recover_workflow_plan,
    render_plan_evaluation,
)
from ..data.artifact_revision import preview_check
from ..evaluation.plan_review import plan_digest
from ..outcomes import supersede_triggering_failure
from ..planning import render_plan
from ..planning.step_decision import effective_step_decision
from ..interpretation.run_check import run_approval_failures
from ..routing import execute_selected_tool, structure_tool_result
from .context import _GraphContext, record_event
from .source_refs import web_source_refs

__all__: list[str] = []


def evaluate_plan(context: _GraphContext, state: AgentState) -> dict:
    plan = WorkflowPlan.model_validate(state["plan"])
    evaluation = evaluate_workflow_plan(
        plan,
        latest_user_message(state["messages"]),
        state.get("project_policy"),
        requirements=state.get("request_requirements"),
        input_confirmation=state.get("input_confirmation"),
    )
    _trace(
        "review",
        f"Plan evaluation {evaluation.status} ({evaluation.score}/100)",
        render_plan_evaluation(evaluation),
    )
    plan_event_type = {
        "approved": "plan.approved",
        "rejected": "plan.rejected",
        "deferred": "plan.deferred",
    }[evaluation.status]
    record_event(
        context,
        state,
        plan_event_type,
        "evaluate_plan",
        evaluation.model_dump(),
    )
    return {"plan_evaluation": evaluation.model_dump()}


def _unapproved_run(state: AgentState, plan: WorkflowPlan) -> str | None:
    """Why the plan's analysis may not start now, or None: its evaluation approved it, and its capability verdict
    still approves this workflow for the current request (a recovered plan, a resumed state or a changed request is
    caught here even if it reached the executor)."""
    decision = TaskDecision.model_validate(plan.decision)
    runs = [step.action for step in plan.steps if step.action in RUN_ACTIONS]
    if decision.action not in RUN_ACTIONS and not runs:
        return None
    evaluation = state.get("plan_evaluation")
    approval = PlanEvaluationResult.model_validate(evaluation) if evaluation else None
    if approval is None or approval.status != "approved":
        return "the plan was not approved by the Plan Evaluator; no analysis was started."
    if approval.plan_sha256 != plan_digest(plan):
        return "the plan changed after the Plan Evaluator approved it; no analysis was started."
    failures = (run_approval_failures(decision, latest_user_message(state["messages"]))
                if decision.action in RUN_ACTIONS else [f"the plan runs {runs[0]}, not its action {decision.action}"])
    return "; ".join(failures) + "; no analysis was started." if failures else None


def execute_tool(context: _GraphContext, state: AgentState) -> dict:
    plan = WorkflowPlan.model_validate(state["plan"])
    step_index = state.get("current_step", 0)
    step = plan.steps[step_index]
    decision = effective_step_decision(plan, step_index)
    lookup = ({"query": (decision.web_query or "")[:300]} if step.action == "web_search" else
              {"library": (decision.library_id or decision.library_name or "")[:160],
               "query": (decision.docs_query or "")[:300]} if step.action == "query_context7" else None)
    _trace(
        "tool",
        f"Executor [{step_index + 1}/{len(plan.steps)}]: {step.action}",
        {
            "kind": "tool_activity",
            "purpose": step.purpose,
            "inputs": [
                field_name
                for field_name, value in step.arguments.items()
                if value not in (None, "")
            ],
        },
    )
    record_event(
        context,
        state,
        "tool.started",
        "execute_tool",
        {
            "step_index": step_index,
            "action": step.action,
            "purpose": step.purpose,
            "arguments": step.arguments,
            "execution_mode": "execute" if EXECUTE_TOOLS else "dry_run",
            "attempt_id": state.get("replan_count", 0),
            **({"lookup": lookup} if lookup is not None else {}),
        },
    )
    execution_started_at = datetime.now().astimezone()
    refusal = _unapproved_run(state, plan)
    revisions: dict = {}
    if refusal is None:  # harness repair P4 (A17): a confirmed preview runs only on the files it showed
        revisions, refusal = preview_check(step.action, decision, getattr(context, "project_policy", None),
                                           state.get("previewed_inputs") if EXECUTE_TOOLS else None)
    if refusal is not None:
        # Items 1-2 (2026-10-14): the approval is checked once more right before an analysis starts.
        record_event(context, state, "tool.refused", "execute_tool", {"step_index": step_index, "action": step.action,
                                                                      "reason": refusal})
        raw_result = f"Error: {refusal}"
    else:
        try:
            raw_result = execute_selected_tool(decision)
        except Exception as exc:
            # An executor fault is a failed step with a reply, never an approved plan left hanging.
            raw_result = f"Error: the {step.action} executor raised {type(exc).__name__}: {exc}"
    result = structure_tool_result(
        step.action,
        decision,
        raw_result,
        persist_log=True,
        persist_execution_log=True,
        attempt_id=state.get("replan_count", 0),
        execution_started_at=execution_started_at,
    )
    _trace(
        "tool",
        f"{step.action} → {result.status}",
        result.summary,
    )
    source_refs = web_source_refs(raw_result) if step.action == "web_search" and result.status == "success" else []
    record_event(
        context,
        state,
        "tool.completed",
        "execute_tool",
        {**result.model_dump(exclude={"raw_output"}), **({"source_refs": source_refs} if source_refs else {})},
    )
    return {
        "tool_result": result.model_dump(),
        "tool_results": [*state.get("tool_results", []), result.model_dump()],
        "input_revisions": {**(state.get("input_revisions") or {}), **revisions},
    }


def evaluate_result(context: _GraphContext, state: AgentState) -> dict:
    plan = WorkflowPlan.model_validate(state["plan"])
    step_index = state.get("current_step", 0)
    evaluation = evaluate_step_result(
        plan,
        step_index,
        state.get("tool_result", {}),
        state.get("replan_count", 0),
    )
    _trace("evaluate", f"Evaluator: {evaluation.status}", evaluation.reason)
    record_event(
        context,
        state,
        "evaluation.recorded",
        "evaluate",
        {
            "step_index": step_index,
            **evaluation.model_dump(),
        },
    )
    update = {"evaluation": evaluation.model_dump()}
    if evaluation.status == "continue":
        update["current_step"] = step_index + 1
    return update


def recover(context: _GraphContext, state: AgentState) -> dict:
    plan = WorkflowPlan.model_validate(state["plan"])
    evaluation = EvaluationResult.model_validate(state["evaluation"])
    recovered, next_step = recover_workflow_plan(
        plan,
        state.get("current_step", 0),
        evaluation,
    )
    replan_count = state.get("replan_count", 0) + 1
    tool_results = supersede_triggering_failure(
        state.get("tool_results", []),
        next_attempt=replan_count,
    )
    _trace(
        "recover",
        (f"Planner recovery plan (attempt {replan_count}/{MAX_RECOVERY_ATTEMPTS})"),
        render_plan(recovered),
    )
    record_event(
        context,
        state,
        "recovery.selected",
        "recover",
        {
            "attempt_id": replan_count,
            "next_step": next_step,
            "plan": recovered.model_dump(),
        },
    )
    return {
        "plan": recovered.model_dump(),
        "decision": recovered.decision,
        "current_step": next_step,
        "replan_count": replan_count,
        "tool_results": [item.model_dump() for item in tool_results],
    }
