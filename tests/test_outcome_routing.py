from __future__ import annotations

import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
    RouterDecision,
    TaskDecision,
)
from netzoo_agent_core.interpretation import hydrate_router_decision  # noqa: E402
from netzoo_agent_core.interpretation.outcome_consistency import select_primary_hypothesis  # noqa: E402


def test_router_schema_allows_a_repairable_empty_outcome_classification():
    schema = RouterDecision.model_json_schema()

    assert "outcome_hypotheses" not in schema["required"]
    assert schema["properties"]["outcome_hypotheses"]["maxItems"] == 3


def test_router_contract_exposes_llm_owned_candidates_and_clarification():
    decision = RouterDecision(
        action="no_tool",
        selected_action="no_tool",
        candidate_actions=["run_lioness_panda", "run_lioness_puma"],
        in_scope=True,
        intent_type="unknown",
        confidence=0.55,
        reason="The regulator type is not specified.",
        clarification_question="Should the network model TF or miRNA regulators?",
    )

    hydrated = hydrate_router_decision(decision, "Build one network per sample")

    assert hydrated.action == "no_tool"
    assert hydrated.candidate_actions == ["run_lioness_panda", "run_lioness_puma", "no_tool"]
    assert hydrated.clarification_question == (
        "Should the network model TF or miRNA regulators?"
    )


def test_router_reason_allows_bounded_repair_explanations():
    reason = "r" * 450

    decision = RouterDecision(
        action="no_tool",
        in_scope=True,
        intent_type="answer_question",
        confidence=0.9,
        reason=reason,
    )

    assert decision.reason == reason
    assert RouterDecision.model_json_schema()["properties"]["reason"][
        "maxLength"
    ] == 600


def test_router_normalizes_a_provider_hypothesis_with_flattened_outcome_fields():
    decision = RouterDecision.model_validate(
        {
            "action": "no_tool",
            "in_scope": True,
            "intent_type": "answer_question",
            "confidence": 0.9,
            "reason": "The request describes a sample-specific miRNA network.",
            "outcome_hypotheses": [
                {
                    "operation": "infer",
                    "artifact_type": "regulatory_network",
                    "entity_types": ["mirna", "gene"],
                    "regulator_types": ["mirna"],
                    "target_types": ["gene"],
                    "granularity": "sample_specific",
                    "unresolved_dimensions": ["confirmation"],
                    "confidence": 0.9,
                    "evidence": [],
                    "assumptions": ["Confirm the network interpretation."],
                }
            ],
        }
    )

    assert decision.outcome_hypotheses[0].outcome.regulator_types == ["mirna"]
    assert decision.outcome_hypotheses[0].outcome.granularity == "sample_specific"


def mirna_network_outcome() -> RequestedOutcome:
    return RequestedOutcome(
        operation="infer",
        artifact_type="regulatory_network",
        entity_types=["mirna", "gene"],
        display_entities=["miRNA", "gene"],
        regulator_types=["mirna"],
        target_types=["gene"],
        granularity="sample_specific",
        unresolved_dimensions=[],
    )


def mirna_measurement_outcome() -> RequestedOutcome:
    return RequestedOutcome(
        operation="acquire",
        artifact_type="measurement_dataset",
        entity_types=["mirna"],
        display_entities=["miRNA"],
        regulator_types=[],
        target_types=[],
        granularity="sample_specific",
        unresolved_dimensions=[],
    )


def hypothesis(
    *,
    outcome: RequestedOutcome | None = None,
    confidence: float = 0.9,
    evidence: list[OutcomeEvidence] | None = None,
    assumptions: list[str] | None = None,
) -> OutcomeHypothesis:
    return OutcomeHypothesis(
        outcome=outcome or mirna_network_outcome(),
        confidence=confidence,
        evidence=evidence
        or [
            OutcomeEvidence(
                dimension="regulator_type",
                value="mirna",
                source="explicit",
                text_span="miRNA",
                rationale="The request explicitly names miRNA.",
            )
        ],
        assumptions=assumptions or [],
    )


def test_task_decision_keeps_hypotheses_separate_from_exact_matches():
    item = hypothesis(assumptions=["network means regulatory network"])

    decision = TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        confidence=0.9,
        reason="advisory hypothesis",
        outcome_hypotheses=[item],
        hypothesis_actions=["run_lioness_puma"],
    )

    assert decision.requested_outcome is None
    assert decision.matched_actions == []
    assert decision.hypothesis_actions == ["run_lioness_puma"]


def unknown_hypothesis() -> OutcomeHypothesis:
    return OutcomeHypothesis(
        outcome=RequestedOutcome(
            operation="unknown",
            artifact_type="unknown",
            granularity="not_applicable",
            unresolved_dimensions=[],
        ),
        confidence=0.9,
        evidence=[],
        assumptions=[],
    )


def test_tied_hypotheses_have_no_primary_outcome():
    first = hypothesis(confidence=0.9)
    second = hypothesis(
        confidence=0.9,
        assumptions=["co-expression interpretation"],
    )

    assert select_primary_hypothesis([first, second]) is None


def test_hydration_applies_explicit_typed_workflow_controls():
    decision = TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        intent_type="answer_question",
        confidence=0.95,
        reason="Guidance",
        capability_match_status="exact",
        matched_actions=["run_otter"],
    )

    hydrated = hydrate_router_decision(
        decision,
        "Prefer GPU acceleration and use precision=single. Advice only.",
    )

    assert hydrated.computing == "gpu"
    assert hydrated.precision == "single"
    assert hydrated.should_execute is False


def test_hydration_preserves_tied_hypotheses_without_primary_outcome():
    route = RouterDecision(
        action="no_tool",
        in_scope=True,
        intent_type="answer_question",
        confidence=0.9,
        reason="network type is ambiguous",
        outcome_hypotheses=[
            hypothesis(outcome=mirna_network_outcome(), confidence=0.8),
            hypothesis(
                outcome=mirna_network_outcome().model_copy(
                    update={
                        "artifact_type": "coexpression_network",
                        "entity_types": ["gene"],
                        "regulator_types": [],
                        "target_types": [],
                    }
                ),
                confidence=0.8,
            ),
        ],
    )

    decision = hydrate_router_decision(route, "Which sample network should I infer?")

    assert decision.requested_outcome is None
    assert len(decision.outcome_hypotheses) == 2


def test_motivating_sentences_are_not_production_routing_rules():
    root = Path(__file__).parents[1] / "scripts"
    production = "\n".join(
        path.read_text(encoding="utf-8") for path in root.rglob("*.py")
    ).casefold()

    assert "if i want to get sample specific network data" not in production
    assert "if i want to get sample specific mi-rna network data" not in production


