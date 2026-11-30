"""R17 (2026-11-27): the answer to a question does not lose the normalization step that question's plan showed.

Live: turn 1 asked about inputs for NORMALIZE-EXPRESSION -> SPONGE -> LIONESS-PANDA -> PORCUPINE; after "yes, use the
files in <folder>" the model planned PORCUPINE alone (the folder also held ready networks), R4 made it LIONESS-PANDA ->
PORCUPINE, and the plan ran LIONESS-PANDA on raw counts with a "Normalize first" option beside it.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.task_state import TaskFact, TaskState  # noqa: E402
from netzoo_agent_core.graph.lean_call import _asked_steps  # noqa: E402
from netzoo_agent_core.lean import carried_normalization  # noqa: E402

ASKED = ["NORMALIZE-EXPRESSION", "SPONGE-PRIORS", "LIONESS-PANDA", "PORCUPINE"]
FOLLOW = "Previous NetZoo goal: Raw counts from 30 tumours; which pathways vary?\nUser follow-up: yes, use the files in x/"


def test_the_asked_normalization_is_put_back_before_networks_built_from_expression():
    assert carried_normalization(FOLLOW, ["LIONESS-PANDA", "PORCUPINE"], ASKED) == [
        "NORMALIZE-EXPRESSION", "LIONESS-PANDA", "PORCUPINE"]
    assert carried_normalization(FOLLOW, ["PANDA"], ASKED)[0] == "NORMALIZE-EXPRESSION"


def test_nothing_is_carried_without_an_asked_normalization_or_when_it_does_not_apply():
    assert carried_normalization(FOLLOW, ["LIONESS-PANDA", "PORCUPINE"], ["LIONESS-PANDA", "PORCUPINE"]) == [
        "LIONESS-PANDA", "PORCUPINE"]
    assert carried_normalization(FOLLOW, ["PORCUPINE"], ASKED) == ["PORCUPINE"]  # ready networks: no expression read
    tpm = FOLLOW.replace("Raw counts", "TPM values")
    assert carried_normalization(tpm, ["LIONESS-PANDA", "PORCUPINE"], ASKED) == ["LIONESS-PANDA", "PORCUPINE"]
    assert carried_normalization(FOLLOW, ASKED, ASKED) == ASKED  # already there


def test_the_asked_plan_is_read_from_the_answered_agent_question():
    fact = TaskFact(question_id="agent:x:1", source="agent", what="+".join(ASKED), question="Use this folder?",
                    value="yes", answer_quote="yes", turn=1)
    assert _asked_steps(TaskState(task_id="t", facts=[fact]).model_dump(mode="json")) == ASKED
    assert _asked_steps(TaskState(task_id="t", facts=[fact], status="closed")) == []
    assert _asked_steps(None) == []
