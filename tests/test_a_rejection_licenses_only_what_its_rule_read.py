"""A narrow rejection is not a licence to rewrite the outcome.

A request that named PANDA and three files was interpreted almost correctly --
`operation` infer and `artifact_type` regulatory_network, both with evidence --
and rejected on one field: `granularity` was `not_applicable`, which the ontology
refuses for a regulatory network. The review, asked to fix that, rewrote the
whole outcome and introduced failures the first pass did not have, including
`input_artifact=regulatory_network`. Both attempts failed and the user saw a
validation error. Reproduced 4 of 4 (Log 125).

The scope of a repair is now collected from the rules that fired rather than
parsed out of their codes. That distinction is the point: a table from code to
field list is read far from the check it describes and drifts from what the
check actually examines, and it makes the system act on the spelling of a code
instead of on the rule behind it. Each rule declares its scope beside the fields
it reads, and two parts are derived rather than declared -- the field behind an
evidence dimension, and the fields an ontology opens when `artifact_type`
legitimately changes.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    SemanticInterpretation, SemanticPatch,
)

TASK = (
    "Run PANDA using these local files:\n"
    "expression_file=/work/expression.tsv\n"
    "motif_file=/work/motif.tsv\n"
    "ppi_file=/work/ppi.tsv"
)


def first_pass() -> SemanticInterpretation:
    """The reading a live round returns for that request, field for field."""
    return SemanticInterpretation.model_validate({
        "request_mode": "execute",
        "semantic_goal": "Run PANDA with specified local files.",
        "outcome_hypotheses": [{
            "outcome": {
                "operation": "infer", "input_artifacts": [],
                "artifact_type": "regulatory_network", "entity_types": [],
                "regulator_types": [], "target_types": [],
                "granularity": "not_applicable", "unresolved_dimensions": [],
            },
            "confidence": 0.9,
            "evidence": [
                {"dimension": "operation", "value": "infer", "source": "explicit",
                 "text_span": "Run PANDA using these local files",
                 "rationale": "The request asks for PANDA to be run."},
                {"dimension": "artifact_type", "value": "regulatory_network",
                 "source": "inferred",
                 "rationale": "PANDA produces a regulatory network."},
            ],
        }],
    })


def sprawling_patch() -> SemanticPatch:
    """What the review returns: the one field, plus a rewrite of everything else.

    `input_artifacts` holding output artifact names is the shape that actually
    appeared at attempt 2 and is what turned a one-field rejection into a failed
    round.
    """
    return SemanticPatch.model_validate({
        "hypothesis_index": 0,
        "outcome": {
            "granularity": "aggregate",
            "input_artifacts": ["regulatory_network", "multi_omic_network"],
            "entity_types": ["tf"],
            "regulator_types": ["tf"],
            "target_types": ["gene"],
        },
        "evidence_additions": [],
        "evidence_removals": [],
    })


# --- what the rejection licenses ---------------------------------------------


# --- what the merge does with it ---------------------------------------------


# --- the ontology opens what a corrected artifact governs ---------------------


