from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)

_TASK = "Run PANDA with data/expression.tsv for human, output to outputs/p.tsv"


def _hypothesis(*, input_artifacts, evidence):
    return OutcomeHypothesis(
        outcome=RequestedOutcome(
            operation="infer",
            input_artifacts=input_artifacts,
            artifact_type="regulatory_network",
            granularity="aggregate",
        ),
        confidence=1.0,
        evidence=evidence,
    )


def _grounded(dimension, value, span):
    return OutcomeEvidence(
        dimension=dimension, value=value, source="explicit",
        text_span=span, rationale="stated in the request",
    )


def _inferred(dimension, value):
    return OutcomeEvidence(
        dimension=dimension, value=value, source="inferred", rationale="implied",
    )


def _base_evidence():
    return [
        _grounded("input_artifact", "expression_matrix", "data/expression.tsv"),
        _grounded("operation", "infer", "Run PANDA"),
        _inferred("artifact_type", "regulatory_network"),
        _inferred("granularity", "aggregate"),
    ]


def test_produced_by_does_not_constrain_what_a_request_may_ask():
    """It answers what builds the artifact, never what may be asked of it."""
    from netzoo_agent_core.contracts.artifact_semantics import (
        ARTIFACT_SEMANTICS,
        artifact_field_constraints,
    )

    assert ARTIFACT_SEMANTICS["regulatory_network"].operations is None
    assert "operation" not in artifact_field_constraints("regulatory_network")


