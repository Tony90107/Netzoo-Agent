"""Phase 7.2 (2026-12-01): a lean question the task already asked is not asked as new. No model calls."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.task_state import PendingQuestion, TaskFact, TaskState  # noqa: E402

from test_lean_graph import form, run  # noqa: E402

Q = "Do you want one network for the whole cohort, or one network per tumour?"


def _ask(task_state, question=Q):
    task = "Previous NetZoo goal: Build networks for my 40 tumours.\nUser follow-up: I'm not sure, what do you think?"
    result, _ = run(task, form(steps=["PANDA", "LIONESS-PANDA"], decision="ASK", question=question,
                               unsure_quote="I'm not sure"), task_state=task_state)
    return TaskDecision.model_validate(result["decision"])


def _state(**fields):
    return TaskState(task_id="t", goal="Build networks for my 40 tumours.", rounds=1, turns=1, **fields).model_dump()


def test_a_new_question_is_asked_as_the_model_wrote_it():
    decision = _ask(None)
    assert decision.core.kind == "ASK" and decision.core.facts[0].question == Q


def test_a_question_answered_before_quotes_the_answer_and_is_not_asked_again():
    fact = TaskFact(question_id="agent:x", source="agent", question=Q.replace("whole cohort", "cohort"),
                    value="yes", answer_quote="one per tumour, please", turn=1)
    decision = _ask(_state(facts=[fact]))
    text = decision.core.facts[0].question
    assert text.startswith('You already answered this: "one per tumour, please"') and "Nothing runs" in text
    assert decision.clarification_question.startswith("You already answered this")
    assert decision.core.evidence["lean"]["repeated"] == "answered"
    assert decision.core.evidence["lean"]["model_question"] == Q


def test_a_question_still_open_is_asked_once_more_saying_so():
    pending = PendingQuestion(question_id="agent:x", source="agent", question=Q)
    decision = _ask(_state(pending=[pending]))
    assert decision.core.facts[0].question == f"I asked this before and could not find the answer in your reply: {Q}"


def test_a_different_question_is_not_taken_for_a_repeat():
    pending = PendingQuestion(question_id="agent:x", source="agent", question="Which organism are the samples from?")
    decision = _ask(_state(pending=[pending]))
    assert decision.core.facts[0].question == Q
