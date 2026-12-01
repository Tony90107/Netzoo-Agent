"""Log 146: a guidance request's operation needs no quote when the artifact is known."""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
    OutcomeHypothesis,
    RequestedOutcome,
)

TASK = "Our cohort has about 400 tumour samples. I want to see each tumour's own gene co-expression network."
SPAN = "I want to see each tumour's own gene co-expression network."
MISSING = "hypothesis[0].missing_evidence:operation=infer"


def _hypothesis(artifact="coexpression_network") -> OutcomeHypothesis:
    outcome = RequestedOutcome(
        operation="infer", artifact_type=artifact, entity_types=["gene"],
        granularity="sample_specific" if artifact != "unknown" else "unknown",
    )
    evidence = [] if artifact == "unknown" else [
        OutcomeEvidence(dimension=d, value=v, source="explicit", text_span=SPAN, rationale="t")
        for d, v in (("artifact_type", artifact), ("granularity", "sample_specific"))
    ]
    return OutcomeHypothesis(outcome=outcome, confidence=0.9, evidence=evidence)


