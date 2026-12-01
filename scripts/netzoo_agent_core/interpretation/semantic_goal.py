"""Public summaries derived from validated transient semantic-goal facts."""

from __future__ import annotations

from ..contracts import TaskDecision
from ..routing.outcome_matching import guidance_actions_for


def outcome_routing_state(
    decision: TaskDecision,
    goal: str = "",
    request_mode: str = "unknown",
) -> dict:
    """Build graph state from the deterministic capability-match decision."""
    if decision.recommended_actions:
        candidates = list(decision.recommended_actions)
        relationship = "composition" if len(candidates) > 1 else "single"
    elif len(decision.hypothesis_actions) == 1:
        candidates = guidance_actions_for(decision.hypothesis_actions[0])
        relationship = "composition" if len(candidates) > 1 else "single"
    else:
        candidates = list(decision.hypothesis_actions)
        relationship = "alternatives" if len(candidates) > 1 else "single"
    semantic_goal = {
        "goal": goal,
        "candidates": candidates,
        "unresolved_dimensions": (
            list(decision.requested_outcome.unresolved_dimensions)
            if decision.requested_outcome
            else []
        ),
        "relationship": relationship,
        "match_status": decision.capability_match_status,
        "match_basis": decision.match_basis,
        "request_mode": request_mode,
    }
    return {
        "semantic_goal": semantic_goal,
        "requested_outcome": (
            decision.requested_outcome.model_dump()
            if decision.requested_outcome
            else None
        ),
        "outcome_hypotheses": [
            item.model_dump() for item in decision.outcome_hypotheses
        ],
        "capability_match": {
            "status": decision.capability_match_status,
            "match_basis": decision.match_basis,
            "rejected_methods": [item.model_dump() for item in decision.rejected_methods],
            "matched_actions": decision.matched_actions,
            "hypothesis_actions": decision.hypothesis_actions,
            "alternative_actions": decision.alternative_actions,
            "mismatch_dimensions": decision.mismatch_dimensions,
            "clarification_question": decision.clarification_question,
        },
    }
