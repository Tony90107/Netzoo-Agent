"""An input confirmation's turn (architecture repair phase 3, 2026-11-30).

The answer is kept as data (`contracts.InputConfirmation`, which the classify node, the planner and the plan check
read), and the turn's message is what the request and the user said, written as any follow-up is: "Previous NetZoo
goal: <the request the plan answered>\\nUser follow-up: <the answer>". So the words the user stated in the request (an
output path, the organism, a setting) are there as they were when the plan was made, and no control word is.
"""

from __future__ import annotations

from ..cli.clarification import clarification_continuation, input_choice, input_confirmation
from ..lean.request_facts import FOLLOW_UP

__all__ = ["choose_inputs", "confirm_inputs"]

PREVIOUS_GOAL = "Previous NetZoo goal: "


def confirm_inputs(state, plan, answer: str, *, approved: bool) -> str:
    """Record the user's answer to `plan`'s files on `state` and return the turn's message."""
    state.pending_confirmation = input_confirmation(plan, answer, approved=approved)
    return _message(state, answer)


def choose_inputs(state, plan, assignments: dict[str, str], answer: str) -> str:
    """Record what the user chose for the inputs `plan` still missed (repair 4.2) and return the turn's message. The
    STRING download (outside the six packages) keeps its text continuation, which the older path reads."""
    if (plan.decision or {}).get("action") == "download_string":
        return clarification_continuation(plan, assignments)
    state.pending_confirmation = input_choice(plan, assignments)
    return _message(state, answer)


def _message(state, answer: str) -> str:
    request = next((str(message.content) for message in reversed(state.conversation)
                    if getattr(message, "type", "") in {"human", "user"}), "")
    if not request:
        return answer
    # A request that was itself a follow-up gains one more line, never a nested goal (readers split the first
    # "Previous NetZoo goal" from the newest "User follow-up").
    goal = request if request.startswith(PREVIOUS_GOAL) else PREVIOUS_GOAL + request
    return f"{goal}{FOLLOW_UP}{answer}"
