"""answer-buttons-2026-10-31: an ASK's single question gets Yes/No or option buttons (plus the own-answer row) when
NETZOO_ANSWER_BUTTONS=on; a clicked answer binds exactly the option it shows; typed answers bind as before; off
changes nothing."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.core_decision import CoreDecision, FactQuestion  # noqa: E402
from netzoo_agent_core.engine.task_updates import after_turn, bind_answers  # noqa: E402


def _ask(fact):
    return CoreDecision(kind="ASK", basis="needs_fact", facts=[fact], workflows=list(fact.workflows))


CONFIRM = FactQuestion(question="Before I go ahead, could you confirm this about your data? (yes or no)",
                       workflows=["DRAGON"], contract_quote="sample-ID set equality", depends_on="jev:condition")
GROUPS = FactQuestion(question="One group each, or several groups at once?", workflows=["CONDOR"],
                      outcomes={"one_group": ["CONDOR"], "several_groups": []}, depends_on="group_membership")


def _state(core):
    return after_turn(None, {"decision": {"core": core.model_dump(mode="json")}}, "request")


def test_typed_answers_bind_as_before(monkeypatch):
    monkeypatch.setenv("NETZOO_ANSWER_BUTTONS", "on")
    _after, bound, _ = bind_answers(_state(_ask(CONFIRM)), "Yes, they are different tumours.")
    assert [b.value for b in bound] == ["yes"]
    _after, bound, _ = bind_answers(_state(_ask(CONFIRM)), "Not sure, let me check.")
    assert bound == []


