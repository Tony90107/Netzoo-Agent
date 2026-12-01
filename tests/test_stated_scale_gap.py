"""Log 294: a stated scale the ontology gives a result no other way is a gap, not a failure.

"Which tool finds gene communities separately for each patient, with
individual-specific networks split into modules per patient?" was read as a
per-patient community assignment. The ontology gives communities one scale, so
the reading was rejected; its repair to aggregate contradicted the stated scale;
both attempts failed and the reply was "Semantic routing output failed
validation". Replayed from the recorded replies (Log 293).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence, OutcomeHypothesis, RequestedOutcome,
)

FIXTURE = json.loads((HERE / "log294_communities_calls.json").read_text(encoding="utf-8"))
TASK = FIXTURE["prompt"]
PER_SAMPLE = RequestedOutcome(operation="infer", artifact_type="community_assignment", granularity="sample_specific")


def _reading(outcome=PER_SAMPLE):
    # As validation sees it after restoration, which quotes the stated scale.
    return OutcomeHypothesis(outcome=outcome, confidence=0.9, evidence=[
        OutcomeEvidence(dimension="artifact_type", value="community_assignment", source="explicit",
                        text_span="finds gene communities separately for each patient", rationale="communities"),
        OutcomeEvidence(dimension="granularity", value="sample_specific", source="explicit",
                        text_span="individual-specific networks", rationale="stated scale"),
    ])


