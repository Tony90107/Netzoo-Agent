"""Log 148: explicit evidence may narrow the typed outcome's candidates, never widen them."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)


def _hypothesis(granularity: str, granularity_source: str) -> OutcomeHypothesis:
    outcome = RequestedOutcome(
        operation="unknown", input_artifacts=["expression_matrix"],
        artifact_type="coexpression_network", entity_types=["gene", "sample"],
        granularity=granularity,
    )
    evidence = [
        OutcomeEvidence(dimension="artifact_type", value="coexpression_network",
                        source="explicit", text_span="gene co-expression network", rationale="t"),
        OutcomeEvidence(dimension="granularity", value=granularity, source=granularity_source,
                        text_span="each tumour's own" if granularity_source == "explicit" else None,
                        rationale="t"),
        OutcomeEvidence(dimension="input_artifact", value="expression_matrix",
                        source="explicit", text_span="RNA-seq", rationale="t"),
    ]
    return OutcomeHypothesis(outcome=outcome, confidence=0.9, evidence=evidence)


