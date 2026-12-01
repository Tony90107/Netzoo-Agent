"""The classify node for a turn that continues a workflow the user picked (architecture repair 4.2, 2026-11-30).

A WorkflowContinuation is typed state the engine built from the user's own choice: "/execute" on a previewed plan, or
"continue" to the step a chain offers next. Its decision is planned from the continuation by code
(`continuation_invocation.continue_workflow`); no model reads the turn. Before, such a turn went down the older
routing path, which then ran its Jev layers over a decision no model had made. A continuation the user changed
(`recheck`, engine/recheck.py) is a request again: the lean decider reads it.
"""

from __future__ import annotations

__all__ = ["classify_continuation", "direct_continuation"]


def direct_continuation(state: dict) -> bool:
    continuation = state.get("workflow_continuation")
    return bool(continuation) and not continuation.get("recheck")


def classify_continuation(context, state: dict, user_task: str) -> dict:
    from ..contracts import LLMUsage
    from ..interpretation.continuation_core import continuation_core, with_core
    from ..interpretation.request_requirements import read_request_requirements, with_routing
    from ..interpretation.task_answers import clarification_rounds
    from ..llm import latest_user_message
    from .context import record_event
    from .continuation_invocation import continue_workflow

    from .operation_authority import with_operation_authority

    usage = LLMUsage.model_validate(state.get("token_usage") or {})
    # What the turn's own words forbid still holds ("That is the right workflow, but do not run it."): this only
    # removes authority, as after every routing path.
    invocation = with_operation_authority(
        context, state, read_request_requirements(latest_user_message(state["messages"])),
        continue_workflow(context, state, user_task, usage))
    # Values the user stated in the request this turn continues, carried as validated typed state, are theirs too.
    requirements = read_request_requirements(
        latest_user_message(state["messages"]),
        carried=(state.get("workflow_continuation") or {}).get("parameters")
        if invocation.reason_code == "workflow_continuation" else None)
    decision = invocation.decision
    if decision.run_verdict is not None:  # the verdict holds for this turn's request (plan item 2)
        decision = decision.model_copy(update={"run_verdict": decision.run_verdict.model_copy(
            update={"request_sha256": requirements.source_sha256})})
    core = clarification_rounds(continuation_core(decision, user_task, reason_code=invocation.reason_code),
                                state.get("task_state"))
    decision = with_core(decision, core)
    record_event(context, state, "core.decision", "classify", core.model_dump(mode="json"))
    record_event(context, state, "decision.recorded", "classify", {
        "action": decision.action, "confidence": decision.confidence, "in_scope": decision.in_scope,
        "reason": decision.reason, "reason_code": invocation.reason_code,
        "recommended_actions": decision.recommended_actions})
    requirements = with_routing(requirements, decision, invocation.routing_state)
    carried = (state.get("workflow_continuation") or {}).get("carried") or {}
    if carried and invocation.reason_code == "workflow_continuation":
        # The files the earlier request named by their words: found, for the plan to ask the user to confirm (stage 2:
        # the typed record the planner already reads for a missing-input answer's found files).
        from ..contracts.interaction import InputConfirmation

        state = {**state, "input_confirmation": InputConfirmation(
            approved=False, decision=decision.model_dump(), carried=dict(carried)).model_dump()}
    return {
        **({"input_confirmation": state["input_confirmation"]} if carried else {}),
        "decision": decision.model_dump(),
        "request_requirements": requirements.model_dump(mode="json"),
        "workflow_continuation": None,
        "token_usage": invocation.usage.model_dump(),
        "budget_warnings": invocation.budget_warnings,
        **invocation.routing_state,
    }
