"""Regressions at semantic, recommendation and final-answer boundaries."""
from pathlib import Path
import sys

from typing import get_args

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import netzoo_agent as agent  # noqa: E402
from netzoo_agent_core.contracts.artifact_semantics import ARTIFACT_SEMANTICS  # noqa: E402
from workflow_registry import ArtifactType  # noqa: E402


def hypothesis(artifact="sample_cluster_assignment", entities=None, granularity="aggregate", **extra):
    outcome = agent.RequestedOutcome(
        operation="analyze", input_artifacts=["mutation_matrix"],
        artifact_type=artifact, entity_types=entities if entities is not None else ["sample"],
        granularity=granularity, **extra,
    )
    dimensions = [("operation", outcome.operation), ("input_artifact", "mutation_matrix"),
                  ("artifact_type", artifact), ("granularity", granularity)]
    dimensions.extend(("entity_type", entity) for entity in outcome.entity_types)
    return agent.OutcomeHypothesis(outcome=outcome, confidence=.9, evidence=[
        agent.OutcomeEvidence(dimension=key, value=value, source="inferred", rationale="Test inference")
        for key, value in dimensions
    ])


def test_every_artifact_type_has_explicit_output_semantics():
    assert set(ARTIFACT_SEMANTICS) == set(get_args(ArtifactType))




