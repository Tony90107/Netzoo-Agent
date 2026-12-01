from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from netzoo_agent_core.contracts import (  # noqa: E402
    IntentDecision,
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)
from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    SemanticInterpretation,
    SemanticReview,
)
from netzoo_agent_core.llm import build_semantic_interpreter_prompt  # noqa: E402
from netzoo_agent_core.llm import build_intent_router_prompt  # noqa: E402


def evidence(
    dimension: str,
    value: str,
    *,
    source: str = "explicit",
    text_span: str | None = None,
) -> OutcomeEvidence:
    return OutcomeEvidence(
        dimension=dimension,
        value=value,
        source=source,
        text_span=text_span,
        rationale=f"Evidence for {dimension}.",
    )


def test_semantic_interpretation_schema_forbids_an_empty_result():
    with pytest.raises(ValidationError):
        SemanticInterpretation(
            semantic_goal="No outcome",
            outcome_hypotheses=[],
        )


def test_review_normalizes_misplaced_hypothesis_metadata_without_losing_evidence():
    payload = {
        "request_mode": "guidance",
        "semantic_goal": "Explain cohort clustering",
        "outcome_hypothesis": {
            "operation": "analyze",
            "artifact_type": "sample_cluster_assignment",
            "entity_types": ["sample"],
            "granularity": "aggregate",
        },
        "confidence": 0.9,
        "evidence": [evidence("entity_type", "sample", text_span="patients").model_dump()],
        "assumptions": [],
    }

    review = SemanticReview.model_validate(payload)

    assert review.outcome_hypothesis.confidence == 0.9
    assert review.outcome_hypothesis.outcome.artifact_type == "sample_cluster_assignment"
    assert review.outcome_hypothesis.evidence[0].text_span == "patients"
    assert "confidence" in payload  # Do not mutate provider data.

    conflicting = {**payload, "outcome_hypothesis": {
        **payload["outcome_hypothesis"], "confidence": 0.2,
    }}
    with pytest.raises(ValidationError):
        SemanticReview.model_validate(conflicting)
    with pytest.raises(ValidationError):
        SemanticReview.model_validate({**payload, "action": "run_sambar"})


def test_semantic_interpreter_prompt_has_no_workflow_selection_authority():
    prompt = build_semantic_interpreter_prompt()

    assert "Never select a workflow or action" in prompt
    assert "candidate_actions" not in prompt
    assert "run_puma" not in prompt
    assert "PUMA" not in prompt
    assert "text_span" in prompt
    assert "estimating each patient's network" in prompt
    assert "Do not select a workflow from a fixed keyword-to-tool table" in prompt
    assert "request_mode" in prompt
    assert "complete request" in prompt
    assert "keyword or a fixed phrase" in prompt
    assert "not in scientific evidence" in prompt
    assert "generic dimension selection_tag" in prompt


def test_intent_router_contract_can_only_choose_answer_or_execute():
    schema = IntentDecision.model_json_schema()

    assert set(schema["properties"]) == {"mode", "confidence", "reason"}
    assert schema["properties"]["mode"]["enum"] == ["answer", "execute"]
    assert "action" not in schema["properties"]
    assert "outcome_hypotheses" not in schema["properties"]
    assert "clarification_question" not in schema["properties"]


def test_intent_router_prompt_has_no_semantic_or_workflow_authority():
    prompt = build_intent_router_prompt()

    assert "Choose only whether" in prompt
    assert "Never select or name a workflow" in prompt
    assert "outcome_hypotheses" not in prompt
    assert "candidate_actions" not in prompt
    assert "run_puma" not in prompt


REVERSE_HISTORY_TASK = (
    "Previously I used SAMBAR for somatic mutations. That analysis is finished. "
    "Now I have a gene expression matrix, TF motif priors and PPI data. Which "
    "workflow can infer a separate TF-to-gene regulatory network for each "
    "patient? Advice only."
)


def _reverse_history_hypothesis(items: list[OutcomeEvidence]) -> OutcomeHypothesis:
    return OutcomeHypothesis(
        outcome=RequestedOutcome(
            operation="infer",
            input_artifacts=["expression_matrix"],
            artifact_type="regulatory_network",
            regulator_types=["tf"],
            target_types=["gene"],
            granularity="sample_specific",
        ),
        confidence=0.9,
        evidence=items,
    )


def test_a_blank_span_no_longer_reaches_the_census_because_the_contract_rejects_it():
    """Where "explicit with no quote" is now stopped.

    The census used to count this shape; it counted 281 of them across the live
    record, and 79% of the entries in that family cost the whole interpretation.
    The rule was in the prompt all along and in no contract, so the schema kept
    inviting it. It is refused at parse time now, which is why the counter above
    can only be zero.
    """
    with pytest.raises(ValidationError):
        evidence("operation", "infer", text_span="   ")
    with pytest.raises(ValidationError):
        evidence("operation", "infer")

    # Inference is never asked for a quote, and is untouched.
    assert evidence("operation", "infer", source="inferred").text_span is None
