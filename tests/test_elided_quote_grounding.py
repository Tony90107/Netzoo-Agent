"""Log 182: a quote that marks an omission is grounded segment by segment."""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    OutcomeEvidence,
)

TASK = (
    "For the same individuals I have gene expression (data/blind-neutral/case-7/layer1.tsv) "
    "and methylation (layer2.tsv). I want to know which methylation sites and genes are "
    "directly associated, not linked indirectly through other variables."
)


def _quote(span: str, dimension: str = "artifact_type", value: str = "multi_omic_network"):
    return OutcomeEvidence(dimension=dimension, value=value, source="explicit",
                           text_span=span, rationale="test")


