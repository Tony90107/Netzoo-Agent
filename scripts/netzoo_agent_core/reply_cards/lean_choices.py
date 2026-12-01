"""Option cards for the lean decider's answers (2026-11-30, user: offering choices to pick from matters).

The older routing path built its cards from its own decisions (ties, capability gaps, alternatives); the lean decider
makes none of those, so its answers offered no choice. Here a lean answer about workflows offers them:

- an explanation naming registered workflows (how a method works, how two differ) offers "Plan <workflow>" for each;
- a question whose workflows are alternatives (not one contract chain such as LIONESS-PANDA -> PORCUPINE) offers
  "Plan <workflow>" for each, and "How do they differ?".

Each option is the user's own pick: "Plan" continues as a picked workflow (typed WorkflowContinuation; planned by code,
previewed, never run unasked), and its description is registry text (what it gives, what it needs), never a model's.
"""

from __future__ import annotations

from workflow_registry import ACTION_DEFINITIONS, OUTPUT_CAPABILITIES, RUN_ACTIONS

from .contracts import MAX_OPTIONS, ReplyChoices, ReplyOption
from .method_notes import gives, needs_line
from .phrases import clip

__all__ = ["lean_workflow_actions", "lean_workflow_choices"]


def lean_workflow_actions(core) -> list[str]:
    """The registered workflows (run actions) a lean ASK or EXPLAIN is about, in its order."""
    if core is None or core.basis != "lean" or core.kind not in ("ASK", "EXPLAIN"):
        return []
    by_name = {definition.workflow: action for action, definition in ACTION_DEFINITIONS.items() if action in RUN_ACTIONS}
    return list(dict.fromkeys(by_name[name] for name in core.workflows if name in by_name))


def _chained(actions: list[str]) -> bool:
    """Two of the workflows hand one's result to the other (the contracts' handoff_targets): a chain, not a choice."""
    return any(after in (OUTPUT_CAPABILITIES[before].handoff_targets or ())
               for before in actions for after in actions if before != after)


def _option(action: str) -> ReplyOption:
    name = ACTION_DEFINITIONS[action].workflow
    parts = [part for part in (gives(action), f"needs {needs_line(action)}" if needs_line(action) else "") if part]
    return ReplyOption(key=f"plan-{action}", label=clip(f"Plan {name}", 80),
                       description=clip(" · ".join(parts) + " · nothing runs until you approve the plan", 260),
                       answer=f"Plan {name} for my request", action=action, resolution="plan_workflow")


def lean_workflow_choices(core) -> ReplyChoices | None:
    actions = lean_workflow_actions(core)
    if not actions:
        return None
    if core.kind == "ASK":
        if len(actions) < 2 or _chained(actions):
            return None  # one workflow, or steps of one chain: the question is about something else
        names = [ACTION_DEFINITIONS[action].workflow for action in actions[:MAX_OPTIONS - 1]]
        differ = ReplyOption(key="differ", label="How do they differ?",
                             description="Explains the differences from the workflow descriptions; runs nothing.",
                             answer=f"How do {', '.join(names[:-1])} and {names[-1]} differ for my request?",
                             resolution="follow_up")
        return ReplyChoices(header="Workflows", question="Pick a workflow to plan, or ask how they differ.",
                            options=[*(_option(action) for action in actions[:MAX_OPTIONS - 1]), differ],
                            ordering="In the order the question names them; not a recommendation.")
    return ReplyChoices(header="Next", question="Plan one of these for your data? Nothing runs until you approve it.",
                        options=[_option(action) for action in actions[:MAX_OPTIONS]],
                        ordering="In the order the answer names them; not a recommendation.")
