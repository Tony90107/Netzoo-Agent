"""asked-history-2026-10-29 (j8 Z22): a question a later round replaced unanswered is remembered -- never asked again
for Jev's own questions, still open for a data confirm (jev-guard review)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.task_state import TaskState, load_task_state  # noqa: E402
from netzoo_agent_core.engine.task_updates import after_turn  # noqa: E402

WHICH = "I'm not sure which of those two files my supervisor wants me to use."
DATA = "Our values are raw counts."
LINE = "BONOBO requires log-transformed expression."


def _ask(*facts):
    return {"decision": {"core": {"kind": "ASK", "facts": list(facts)}}}


def _jev(what, quote, **more):
    return {"depends_on": what, "by_code": False, "question": "Which of the files do you have?", "user_quote": quote,
            "workflows": ["LIONESS-DRAGON"], **more}


AGENT = {"depends_on": "", "by_code": False, "question": "Is it the 800-protein panel?", "user_quote": WHICH,
         "workflows": ["LIONESS-DRAGON"], "contract_quote": ""}


def test_an_answered_question_is_not_kept_as_asked_and_a_closed_task_starts_clean():
    state = after_turn(None, _ask(_jev("jev:which_file", WHICH)), "task")
    state = state.model_copy(update={"pending": []})  # bound this turn: the binder moved it to facts
    state = after_turn(state, _ask(AGENT), "task")
    assert state.asked == []
    closed = after_turn(state, {"decision": {"core": {"kind": "DO"}}}, "task")
    assert closed.status == "closed" and after_turn(closed, _ask(AGENT), "new").asked == []


def test_a_version_1_state_still_loads():
    old = TaskState(task_id="t").model_dump()
    old.pop("asked")
    old["version"] = 1
    assert load_task_state({"task_state": old}).asked == []


