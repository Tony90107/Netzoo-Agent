"""Log 150: a patch keeps untouched hypotheses; divergent artifact readings stay a choice."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeHypothesis,
    RequestedOutcome,
)


def _regulatory(**update) -> OutcomeHypothesis:
    fields = dict(operation="infer", artifact_type="regulatory_network",
                  granularity="sample_specific", input_artifacts=[])
    fields.update(update)
    return OutcomeHypothesis(outcome=RequestedOutcome(**fields), confidence=0.9)


def _tf_activity() -> OutcomeHypothesis:
    return OutcomeHypothesis(
        outcome=RequestedOutcome(operation="infer", artifact_type="tf_activity_matrix",
                                 granularity="aggregate", input_artifacts=[]),
        confidence=0.85,
    )


