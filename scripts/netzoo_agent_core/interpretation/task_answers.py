"""Harness repair P3 (ROUND-P3.md): what a task's answers and rounds do in the next turn, in code.

- A wait on a `needs_fact` dimension or a candidate count the user answered is settled by that answer through its own
  code-owned outcomes: the row is given by the workflows the answer leads to, or not available with the answer as its
  reason. It is never asked again. Agent questions are only recorded: what their yes or no leads to is the model's
  writing (ask_facts open item 1), so the next reading decides with the reply in its words.
- After two rounds of clarification (spec 7.2) an ASK or CLARIFY is marked exhausted: it keeps its kind and says what is
  missing, but no longer asks; nothing is declined or run for it.
"""

from __future__ import annotations

import re


from ..contracts.task_state import MAX_ROUNDS, TaskState

__all__ = ["EXHAUSTED_NOTE", "clarification_rounds", "exhausted", "exhausted_body",]

EXHAUSTED_NOTE = ("I have asked about this request twice already, so I will not ask again. Below is what is still "
                  "missing; tell me when you know it, or describe a new request. Nothing was ruled out for this, and "
                  "nothing runs until then.")


_ASKING = (("Before I choose a workflow, please tell me:", "Still missing:"),
           ("No workflow has been selected and nothing runs before you answer.", "No workflow has been selected."))


def fold(text: str) -> str:
    """Words compared across turns: case, underscores, punctuation and thousands commas set aside."""
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", (text or "").casefold().replace("_", " "))
    return " ".join(re.sub(r"[^\w.+-]+", " ", text).split()).strip(" .")


def exhausted_body(content: str) -> str:
    """exhausted-wording-2026-10-28: an ASK body under EXHAUSTED_NOTE says what is missing, never asks it again (j5
    W18 turn 3: "I will not ask again" and then "please tell me" the same question). As the reply that answers
    nothing already does (`engine.task_updates`: "Still missing:")."""
    from .ask_facts import CONFIRM_ASKING  # the guard's data confirm, said as missing too (j4 S35 re-ask)

    for asking, saying in (*_ASKING, *CONFIRM_ASKING):
        content = content.replace(asking, saying)
    return content


def _state(task_state) -> TaskState | None:
    if task_state is None or isinstance(task_state, TaskState):
        return task_state
    return TaskState.model_validate(task_state)


def clarification_rounds(core, task_state):
    """The call, marked exhausted when the task already asked its two rounds and would ask again."""
    state = _state(task_state)
    if state is None or state.status == "closed" or core.kind not in ("ASK", "CLARIFY") or state.rounds < MAX_ROUNDS:
        return core
    return core.model_copy(update={"evidence": {**core.evidence,
                                                "clarification": {"rounds": state.rounds, "status": "exhausted"}}})


def exhausted(core) -> bool:
    return bool(core is not None and (core.evidence.get("clarification") or {}).get("status") == "exhausted")
