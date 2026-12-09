"""The conversation brief the lean decider reads beside a follow-up (architecture repair phase 7.1, 2026-12-01).

Before, the decider saw only the user's newest words wrapped in "Previous NetZoo goal: ...", a string that kept the
last 4,000 characters (so the original request was the first thing cut), and never its own earlier question or the
user's earlier answers. The brief is written by code from the task's typed state (`contracts.task_state`): the request
that opened the task, what was asked and is still open, and what the user answered, in their words. It is sent as
its own context message; the user's words stay the user message. Nothing in it is the model's own reading. It is
empty for a first request, and NETZOO_CONVERSATION_BRIEF=off leaves it out (for the A/B).
"""

from __future__ import annotations

__all__ = ["bounded", "conversation_brief"]

_GOAL_CHARS = 1_200
_LINE_CHARS = 300


def bounded(text: str, limit: int, head: int | None = None) -> str:
    """`text` cut to `limit` characters keeping its head and its tail (the original request and the newest reply)."""
    if len(text) <= limit:
        return text
    head = head if head is not None else limit * 2 // 5
    return f"{text[:head].rstrip()} [...] {text[-(limit - head - 7):].lstrip()}"


def conversation_brief(task_state) -> str:
    """The brief for this task, or "" when there is nothing earlier to say."""
    from ..contracts.task_state import TaskState
    from ..switches import on

    if not on("NETZOO_CONVERSATION_BRIEF") or not task_state:
        return ""
    state = TaskState.model_validate(task_state) if isinstance(task_state, dict) else task_state
    if state.status == "closed" or not (state.goal or state.pending or state.facts):
        return ""
    lines = ["Earlier in this conversation (kept by the app; the user's words are quoted, nothing here is a reading):"]
    if state.goal:
        lines.append(f'- The request that opened this task: "{bounded(state.goal, _GOAL_CHARS)}"')
    for fact in state.known():
        lines.append(f'- Asked: "{bounded(fact.question, _LINE_CHARS)}" The user answered: '
                     f'"{bounded(fact.answer_quote, _LINE_CHARS)}"')
    for question in state.pending:
        about = f" (about {', '.join(question.workflows)})" if question.workflows else ""
        lines.append(f'- Asked and still open{about}: "{bounded(question.question, _LINE_CHARS)}"')
    for question in state.asked:
        lines.append(f'- Asked earlier, replaced without an answer: "{bounded(question.question, _LINE_CHARS)}"')
    lines.append(f"- Questions asked in this task so far: {state.rounds} round(s); at most 2 are asked.")
    return "\n".join(lines)
