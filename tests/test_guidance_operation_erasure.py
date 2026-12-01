"""Log 170: an operation erased for guidance is not re-imposed through its evidence."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)

TASK = (
    "I want one cohort-level gene co-expression network from my expression matrix, "
    "and I need to separate the co-expression that comes from the sequencing batch."
)


def _batch_request() -> OutcomeHypothesis:
    """The recorded Log 168 T2-cobra shape: `infer` quoted, no batch tag."""
    return OutcomeHypothesis(
        outcome=RequestedOutcome(operation="infer", input_artifacts=["expression_matrix"],
                                 artifact_type="coexpression_network", entity_types=["gene"],
                                 granularity="aggregate"),
        confidence=0.9,
        evidence=[OutcomeEvidence(dimension=d, value=v, source="explicit", text_span=s, rationale="t")
                  for d, v, s in (("operation", "infer", "I want one cohort-level gene co-expression network"),
                                  ("artifact_type", "coexpression_network", "gene co-expression network"),
                                  ("input_artifact", "expression_matrix", "my expression matrix"),
                                  ("granularity", "aggregate", "one cohort-level"))],
    )


