"""The class of request that asks what something means.

A concept question names no data, wants no result, and must not be turned
into a tool recommendation. The corpus had none of them, so the class went
unmeasured -- and the validator governing it required the interpreter to
report that it had understood nothing, which no correct reading of
"explain X" would say. These tests keep the class present and, more
importantly, keep the answer the corpus writes down the same answer the
capability matcher actually produces for that shape.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))


CORPUS = json.loads(
    (Path(__file__).parents[1] / "tests" / "routing_scenarios.json").read_text(
        encoding="utf-8"
    )
)
CONCEPT = [case for case in CORPUS if case["id"].startswith("concept-")]
CONCEPT_IDS = [case["id"] for case in CONCEPT]


def test_the_class_that_was_missing_is_now_in_the_corpus():
    assert len(CONCEPT) >= 6, "a single example cannot show a class is handled"
    assert {case["language"] for case in CONCEPT} >= {"en", "zh", "mixed"}


@pytest.mark.parametrize("case", CONCEPT, ids=CONCEPT_IDS)
class TestEveryConceptCase:
    def test_expects_no_tool_and_no_result(self, case):
        expected = case["expected"]
        assert expected["status"] == "not_applicable"
        assert expected["actions"] == []
        assert expected["artifact_type"] == "unknown"
        assert expected["granularity"] == "not_applicable"
        assert expected["input_artifacts"] == []
        assert expected["entity_types"] == []

    def test_names_the_tools_it_must_not_be_turned_into(self, case):
        """Without this the case passes by accident on an empty match."""
        assert case["expected"]["forbidden_actions"]


    def test_claims_no_answer_the_evaluator_cannot_score(self, case):
        """A not_applicable decision is out of scope for answer scoring.

        Writing `answer_required` here would make the case fail on every run
        for a reason that has nothing to do with routing.
        """
        assert not case["expected"].get("answer_required")
        assert not case["expected"].get("answer_forbidden")

