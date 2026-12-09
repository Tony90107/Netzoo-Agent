"""The reply for a lean-decider call (2026-11-20): ASK, DECLINE and EXPLAIN from the call itself; DO by the plan.

`classify_lean` (graph/lean_call.py) keeps what the reply needs in `core.evidence["lean"]`: the question, the reply
line, the EXPLAIN answer (written by the second call from the contracts only) and a DO's plan notes.
"""

from __future__ import annotations

__all__ = ["DECLINE_KIND", "lean_view", "not_done_note", "with_lean_notes"]

DECLINE_KIND = "decline"  # core_views.DECLINE_KIND; core_views imports this module, so it is not imported back


def _lean(core) -> dict:
    return (core.evidence or {}).get("lean") or {}


def lean_view(core, reply) -> dict | None:
    """The whole reply for a lean ASK, DECLINE or EXPLAIN; None for DO (the plan renderers answer it)."""
    from .task_answers import EXHAUSTED_NOTE, exhausted

    found = _lean(core)
    text = (found.get("reply") or "").strip()
    if core.kind == "DO":
        return None
    if core.kind == "EXPLAIN":
        return reply(text, "lean_explain")
    if core.kind == "UNCHECKED":  # repair 4.1: the call failed twice; nothing was chosen or run
        return reply(text, "unchecked")
    if core.kind == "DECLINE":  # a verified refusal (R2, R3, R5); core_view answers the model's own
        return reply(core.declined[0].line if core.declined else text, DECLINE_KIND)
    question = (found.get("question") or "").strip()
    if question and question not in text:
        text = f"{text}\n\n{question}" if text else question
    if exhausted(core):  # harness repair P3: a third round is not asked
        text = f"{EXHAUSTED_NOTE}\n\nStill missing: {question or text}"
    return reply(text, "lean_ask")


def not_done_note(state: dict) -> str:
    """The part of a lean partial DO (R20) that no workflow does, or "" when the plan covers the whole request."""
    core = (state.get("decision") or {}).get("core") or {}
    if core.get("basis") != "lean" or core.get("kind") != "DO" or not core.get("partial"):
        return ""
    lines = [part.get("line") or f'"{part.get("quote", "")}"' for part in core.get("declined") or []]
    return ("This plan covers part of your request. Not done:\n" + "\n".join(f"- {line}" for line in lines)
            if lines else "")


def with_lean_notes(result: dict, state: dict, reply) -> dict:
    """A lean DO's reply with the plan details under it: settings applied from the request, defaults, file checks,
    and steps that run as separate requests. A partial DO (R20) first names the part that is not done (2026-12-06:
    the needs-input reply showed only the input question, so the user never saw that part was dropped)."""
    core = (state.get("decision") or {}).get("core") or {}
    notes = ((core.get("evidence") or {}).get("lean") or {}).get("notes") or []
    note = not_done_note(state)
    if core.get("basis") != "lean" or core.get("kind") != "DO" or not (notes or note) \
            or not result.get("messages"):
        return result
    content = str(result["messages"][-1].content).rstrip()
    if note:
        content = note + "\n\n" + content
    if notes:
        content += "\n\nPlan details:\n" + "\n".join(f"- {note}" for note in notes)
    return {**reply(content, result.get("reply_kind") or ""),
            **{key: value for key, value in result.items() if key not in ("messages", "reply_kind")}}
