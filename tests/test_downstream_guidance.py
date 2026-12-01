"""Log 160: sample-specific composition guidance says what the networks are for next."""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402


def _decision(final: str, aggregate: str, regulators: list[str]) -> TaskDecision:
    outcome = RequestedOutcome(
        operation="infer", artifact_type="regulatory_network", granularity="sample_specific",
        regulator_types=regulators, target_types=["gene"], entity_types=[*regulators, "gene"],
    )
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=1.0, reason="guidance", requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
        capability_match_status="exact", matched_actions=[final],
        recommended_actions=[aggregate, final],
    )


# Log 162: the advisory (form A) replies carry the same notes for the recommended workflow.


def _tie() -> TaskDecision:
    outcome = RequestedOutcome(operation="infer", artifact_type="regulatory_network",
                               granularity="sample_specific")
    return TaskDecision(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=1.0, reason="guidance", requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
        hypothesis_actions=["run_lioness_panda", "run_lioness_puma"],
        capability_match_status="ambiguous",
        clarification_question="Which regulator type should the network model?",
    )


# Log 166: every registered workflow says what its output is for next.
from workflow_registry import DOWNSTREAM_ANALYSES, OUTPUT_CAPABILITIES  # noqa: E402


def test_every_registered_workflow_has_downstream_notes():
    assert set(OUTPUT_CAPABILITIES) <= set(DOWNSTREAM_ANALYSES)
    for heading, notes in DOWNSTREAM_ANALYSES.values():
        assert heading.startswith("Downstream use of the") and heading.endswith(":")
        assert notes


