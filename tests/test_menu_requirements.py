"""Closed-menu phase 1b, step 1: the requirement contract check.

No model calls: each workflow's contract text, the (requirement, candidate) pairs, the strict schema, and the rule that
met or contradicted stands only on a clause verbatim in that workflow's contract.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.menu_reading import (  # noqa: E402
    MenuReading, Requirement, Said, SettingAsked, Wanted,
)
from netzoo_agent_core.interpretation.menu_requirements import (  # noqa: E402
    MAX_PAIRS, requirement_model, requirement_pairs, requirement_text, workflow_contract,
)

OTTER_CLAUSE = "Non-convex objective; netZooPy takes fixed gradient steps."
BONOBO_TASK = "We want a gene co-expression network for each of our 9 biopsies, with a p-value for every edge."


def said(value: str, quote: str) -> Said:
    return Said(status="stated", value=value, basis="explicit", quotes=[quote])


def bonobo_reading() -> MenuReading:
    return MenuReading(wanted=[Wanted(quote="a gene co-expression network for each of our 9 biopsies",
                                      artifact=said("coexpression_network", "a gene co-expression network"),
                                      granularity=said("per_sample", "for each of our 9 biopsies"),
                                      requirements=[Requirement(quote="with a p-value for every edge")])],
                       data=["expression"],
                       settings=[SettingAsked(quote="log2-transformed", workflow="BONOBO", control="log_transformed",
                                              value="true"),
                                 SettingAsked(quote="centered", workflow="BONOBO", control="centered", value="true")])


def test_a_workflow_contract_holds_its_policy_text_and_sheet_lines():
    text = workflow_contract("OTTER")
    assert text.startswith("OTTER: ") and OTTER_CLAUSE in text and "- does not give: " in text
    assert "- gives: " in workflow_contract("BONOBO")


def test_pairs_are_every_requirement_with_every_candidate():
    pairs = requirement_pairs(bonobo_reading(), ["BONOBO", "LIONESS-COEXPRESSION"])
    assert [(p.quote, p.workflow) for p in pairs] == [("with a p-value for every edge", "BONOBO"),
                                                       ("with a p-value for every edge", "LIONESS-COEXPRESSION")]
    many = MenuReading(wanted=[Wanted(quote="x", requirements=[Requirement(quote=f"r{i}") for i in range(10)])])
    assert len(requirement_pairs(many, ["BONOBO", "LIONESS-COEXPRESSION"])) == MAX_PAIRS
    text = requirement_text(BONOBO_TASK, pairs)
    assert 'p2. requirement "with a p-value for every edge" -- workflow LIONESS-COEXPRESSION' in text


def test_requirement_schema_is_strict():
    schema = requirement_model(3).model_json_schema()
    assert set(schema["properties"]) == {"p1", "p2", "p3"}
    pair = schema["$defs"]["RequirementVerdict"]
    assert pair["required"] == ["clause", "verdict"] and pair["additionalProperties"] is False


