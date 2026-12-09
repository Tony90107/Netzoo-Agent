"""Phase 7.1 (2026-12-01): the conversation brief a follow-up's lean call reads, and the goal kept head and tail.
No model calls (a fake client records what the call is sent)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts.task_state import PendingQuestion, TaskFact, TaskState  # noqa: E402
from netzoo_agent_core.lean.brief import bounded, conversation_brief  # noqa: E402

from test_lean_graph import form, run  # noqa: E402

GOAL = "Build networks for my 40 tumours from data/official-toy."
Q = "One network for the cohort, or one per tumour?"


def _state(**fields):
    return TaskState(task_id="t", goal=GOAL, rounds=1, turns=1, **fields)


def test_the_brief_says_the_goal_the_open_question_and_the_answers_in_the_users_words():
    fact = TaskFact(question_id="a", source="agent", question="Is the data human?", value="yes",
                    answer_quote="yes, all human", turn=1)
    brief = conversation_brief(_state(pending=[PendingQuestion(question_id="b", source="agent", question=Q,
                                                               workflows=["PANDA", "LIONESS-PANDA"])],
                                      facts=[fact]))
    assert f'The request that opened this task: "{GOAL}"' in brief
    assert 'Asked: "Is the data human?" The user answered: "yes, all human"' in brief
    assert f'Asked and still open (about PANDA, LIONESS-PANDA): "{Q}"' in brief
    assert "1 round(s)" in brief


def test_no_brief_for_a_first_request_a_closed_task_or_when_switched_off(monkeypatch):
    assert conversation_brief(None) == ""
    assert conversation_brief(_state(status="closed")) == ""
    monkeypatch.setenv("NETZOO_CONVERSATION_BRIEF", "off")
    assert conversation_brief(_state(pending=[PendingQuestion(question_id="b", source="agent", question=Q)])) == ""


def test_the_lean_call_reads_the_brief_as_its_own_message_and_the_blind_reading_never_does():
    state = _state(pending=[PendingQuestion(question_id="b", source="agent", question=Q)]).model_dump()
    task = f"Previous NetZoo goal: {GOAL}\nUser follow-up: one per tumour"
    _, context = run(task, form(steps=["LIONESS-PANDA"]), task_state=state)
    calls = context.lean_client.calls
    form_call = next(call for call in calls if call["response_format"]["json_schema"]["name"] != "LeanWanted")
    roles = [message["role"] for message in form_call["messages"]]
    assert roles == ["system", "system", "user"] and Q in form_call["messages"][1]["content"]
    assert form_call["messages"][2]["content"] == task  # the user's words stay the user message
    reading = [call for call in calls if call["response_format"]["json_schema"]["name"] == "LeanWanted"]
    assert all(Q not in message["content"] for call in reading for message in call["messages"])


def test_a_long_goal_keeps_its_head_and_its_tail():
    text = "ORIGINAL REQUEST " + "x" * 6000 + " NEWEST REPLY"
    cut = bounded(text, 4000, head=1500)
    assert len(cut) <= 4000 and cut.startswith("ORIGINAL REQUEST") and cut.endswith("NEWEST REPLY")
