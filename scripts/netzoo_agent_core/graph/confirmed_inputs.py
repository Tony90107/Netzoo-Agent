"""The classify node for an input confirmation's turn (architecture repair phase 3, 2026-11-30).

The confirmed plan's decision is the turn's decision, with the inputs the user approved or corrected bound to it: no
model reads the turn and no text is parsed back into a decision (R18 used to rebuild it from the continuation's
words, and lost what the words could not hold). The planner then checks the files again, as for any plan.
"""

from __future__ import annotations

__all__ = ["classify_confirmation"]


def classify_confirmation(context, state: dict) -> dict:
    from ..contracts import TaskDecision
    from ..contracts.interaction import InputConfirmation
    from ..interpretation.request_requirements import read_request_requirements
    from ..llm import latest_user_message
    from .context import record_event

    confirmation = InputConfirmation.model_validate(state["input_confirmation"])
    requirements = read_request_requirements(latest_user_message(state["messages"]))
    decision = TaskDecision.model_validate(confirmation.decision)
    bound = {field: value for field, value in confirmation.inputs.items() if field in TaskDecision.model_fields}
    update = {**bound, "should_execute": True} if decision.action != "no_tool" else dict(bound)
    if decision.run_verdict is not None:  # the verdict holds for this turn's request (plan item 2)
        update["run_verdict"] = decision.run_verdict.model_copy(update={"request_sha256": requirements.source_sha256})
    decision = decision.model_copy(update=update)
    record_event(context, state, "confirmation.applied", "classify", {
        "approved": confirmation.approved, "action": decision.action, "inputs": sorted(confirmation.inputs),
        "selected": confirmation.selected, "defaulted": confirmation.defaulted})
    if decision.core is not None:
        record_event(context, state, "core.decision", "classify", decision.core.model_dump(mode="json"))
    return {
        "decision": decision.model_dump(),
        "request_requirements": requirements.model_dump(mode="json"),
        "workflow_continuation": None,
        "method_comparison": None,
        "token_usage": state.get("token_usage"),
        "budget_warnings": state.get("budget_warnings") or [],
        "semantic_goal": {},
        "requested_outcome": None,
        "outcome_hypotheses": [],
        "capability_match": {},
        "study_purpose": None,
    }
