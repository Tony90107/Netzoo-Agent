"""Deterministic matching between requested outcomes and workflow capabilities."""

from __future__ import annotations



from workflow_registry import (
    OUTPUT_CAPABILITIES,
    RecommendedAction,
)



def guidance_actions_for(action: RecommendedAction) -> list[RecommendedAction]:
    """Expand one exact end-to-end action into its registered guidance sequence."""
    capability = OUTPUT_CAPABILITIES[action]
    return [*capability.guidance_predecessors, action]


__all__ = [
    "guidance_actions_for",
]
