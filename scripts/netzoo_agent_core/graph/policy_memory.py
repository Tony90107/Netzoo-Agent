"""Project-policy and durable-memory graph nodes."""

from __future__ import annotations

from ..contracts import (
    AgentState,
    EvaluationResult,
    ToolExecutionResult,
    WorkflowPlan,
    _trace,
)
from .context import _GraphContext, record_event

__all__: list[str] = []


def apply_project_policy(context: _GraphContext, state: AgentState) -> dict:
    project_policy = context.project_policy
    _trace(
        "policy",
        f"Project policy loaded: version={project_policy.policy_version}, "
        f"hash={project_policy.policy_hash[:12]}",
        f"AGENTS={project_policy.agents_path}, workflows={len(project_policy.workflows)}",
    )
    record_event(
        context,
        state,
        "policy.loaded",
        "apply_project_policy",
        {
            "policy_version": project_policy.policy_version,
            "policy_hash": project_policy.policy_hash,
            "agents_path": project_policy.agents_path,
            "workflow_count": len(project_policy.workflows),
        },
    )
    return {"project_policy": project_policy.model_dump()}


def _memory_on() -> bool:
    """NETZOO_MEMORY=off (phase 7, 2026-12-01): evaluations run without long-term memory -- no episode is read or
    written and the profile's preferences are not applied -- instead of someone emptying the memory folder by hand."""
    from ..switches import on

    return on("NETZOO_MEMORY")


def retrieve_memory(context: _GraphContext, state: AgentState) -> dict:
    user_task = str(state["messages"][-1].content)
    if not _memory_on():
        from ..contracts import UserProfile

        record_event(context, state, "memory.retrieved", "retrieve_memory",
                     {"profile_id": context.profile_id, "episode_count": 0, "memory": "off"})
        return {"profile": UserProfile(profile_id=context.profile_id).model_dump(), "retrieved_episodes": []}
    profile = context.profile_store.load(context.profile_id)
    hits = context.episode_store.search_hits(
        context.profile_id,
        user_task,
        limit=3,
        requested_outcome=state.get("requested_outcome"),
    )
    episodes = [hit.episode for hit in hits]
    _trace(
        "memory",
        f"Memory retrieval: profile={profile.profile_id}, episodes={len(episodes)}",
    )
    record_event(
        context,
        state,
        "memory.retrieved",
        "retrieve_memory",
        {
            "profile_id": profile.profile_id,
            "episode_count": len(episodes),
            "episodes": [hit.trace_payload() for hit in hits],
        },
    )
    return {
        "profile": profile.model_dump(),
        "retrieved_episodes": [episode.model_dump() for episode in episodes],
    }


def _goal(state: AgentState) -> str:
    """The request the episode answers, in the user's words (phase 7): the newest human message that is the user's own
    request, without the follow-up wrapping -- never a picked workflow's words or an older marker string."""
    from ..cli.follow_up import CONTINUATION_OPENING
    from ..engine.task_updates import opened_goal

    for message in reversed(state.get("messages") or []):
        text = str(getattr(message, "content", ""))
        if getattr(message, "type", "") != "human" or not text.strip():
            continue
        goal = opened_goal(text)
        if goal and not goal.startswith((CONTINUATION_OPENING, "PREVIOUS_ACTION=", "CONFIRMED_", "CHAIN_NEXT")):
            return goal
    return str(state["messages"][-1].content)


def _record_ledger(context, state, results) -> None:
    """Each executed step's manifest into the profile's research ledger, with the request as the user wrote it (its
    follow-ups too, where an organism is often answered). A failed write is traced, never a failed turn."""
    from ..memory.ledger import record_run

    request = str(state["messages"][-1].content)
    for result in results:
        manifest = (result.metrics or {}).get("run_manifest")
        if result.status != "success" or not manifest:
            continue
        try:
            record_run(context.profile_id, str(manifest), request)
        except (OSError, ValueError) as error:
            _trace("memory", "The research ledger was not updated", f"{type(error).__name__}: {error}")


def consolidate_memory(context: _GraphContext, state: AgentState) -> dict:
    evaluation_data = state.get("evaluation")
    result_data = state.get("tool_results", [])
    if not evaluation_data or not result_data:
        return {}
    evaluation = EvaluationResult.model_validate(evaluation_data)
    if evaluation.status not in {"completed", "failed"} or not _memory_on():
        return {}
    plan = WorkflowPlan.model_validate(state["plan"])
    results = [ToolExecutionResult.model_validate(item) for item in result_data]
    task = _goal(state)
    _record_ledger(context, state, results)  # phase 7.5
    episode = context.episode_store.record(
        profile_id=context.profile_id,
        task=task,
        plan=plan,
        results=results,
        evaluation=evaluation,
        replan_count=state.get("replan_count", 0),
        input_revisions=state.get("input_revisions"),  # harness repair P4
    )
    _trace(
        "memory",
        f"Memory consolidation: recorded episode {episode.episode_id[:8]}",
        f"workflow={episode.workflow}, status={episode.status}",
    )
    record_event(
        context,
        state,
        "memory.consolidated",
        "consolidate_memory",
        {
            "episode_id": episode.episode_id,
            "workflow": episode.workflow,
            "status": episode.status,
        },
    )
    return {}
