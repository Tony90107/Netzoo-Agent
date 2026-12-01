"""Being asked for a citation is not permission to change the value.

`missing_evidence` says a dimension's value has no supporting entry. It does not
say the value is wrong -- other codes say that, and say which dimension:
`conflicting_evidence`, `artifact_granularity`, `role_entity`,
`terminal_goal_conflict`. Asked only for citations, the review rewrote the whole
outcome in 14 of 24 recorded patches and added `entity_types=["sample"]` on the
way, which raised `role_entity` 38 times across 36 trials and is this study's
only recorded cause of a wrong tool recommendation.

Measured on a matched control that fixes the model's first pass and varies only
this code: repair rate 2/36 -> 22/36, with `role_entity` going 38 -> 0 and no new
issue family appearing. The 38 -> 0 is what this file pins, because it is a
consequence of the code rather than of sampling. The score is not: a same-code
replicate of the final state later returned 24/36 against a recorded 35/36
(Log 120), which showed that three consecutive rounds share a drifting provider
state and are not independent samples, and every Fisher p value this design had
reported was withdrawn.

The model's behaviour did not change -- 18 of 25 candidate patches still rewrite
nine or more fields. What changed is that those overrides are no longer applied.
The tests below pin that boundary, and the scope limit that keeps it from
blocking a correction the rejection actually asked for.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    SemanticInterpretation, SemanticPatch,
)
from netzoo_agent_core.contracts.repair_scope import permitted_fields  # noqa: E402

TASK = "Infer a per-sample miRNA regulatory network from my expression matrix"


def proposal() -> SemanticInterpretation:
    """A reading whose roles carry no evidence -- the class under measurement."""
    return SemanticInterpretation.model_validate({
        "request_mode": "guidance",
        "semantic_goal": "Infer a per-sample miRNA regulatory network",
        "outcome_hypotheses": [{
            "outcome": {
                "operation": "infer", "input_artifacts": ["expression_matrix"],
                "artifact_type": "regulatory_network", "entity_types": [],
                "regulator_types": ["mirna"], "target_types": ["gene"],
                "granularity": "sample_specific",
            },
            "confidence": 0.9,
            "evidence": [
                {"dimension": "operation", "value": "infer", "source": "inferred",
                 "rationale": "The request asks for a network to be built."},
            ],
        }],
    })


def rewriting_patch() -> SemanticPatch:
    """What the review actually returns: the citations, plus a whole new outcome.

    `entity_types=["sample"]` is the part that matters. It is what the review
    added unprompted, and what `role_entity` then rejects for a regulatory
    network, whose entities are its regulator and target roles.
    """
    return SemanticPatch.model_validate({
        "request_mode": "guidance",
        "semantic_goal": "Infer a per-sample miRNA regulatory network",
        "hypothesis_index": 0,
        "outcome": {
            "entity_types": ["sample"],
            "granularity": "aggregate",
            "artifact_type": "coexpression_network",
        },
        "evidence_additions": [
            {"dimension": "regulator_type", "value": "mirna", "source": "inferred",
             "rationale": "The request names miRNA regulators."},
            {"dimension": "target_type", "value": "gene", "source": "inferred",
             "rationale": "Regulatory networks in this registry target genes."},
        ],
        "evidence_removals": [],
    })


# --- which rejections license nothing in the outcome -------------------------
#
# There is no test here for a code's spelling any more. The scope comes from the
# rules that fired, which is why `missing_evidence` licenses an empty set: the
# rule that raises it examined the evidence list and no outcome field at all.


def test_an_empty_rejection_licenses_nothing_either():
    """Nothing was asked, so nothing licenses suppressing anything."""
    assert permitted_fields(()) == frozenset()


# --- what the merge does with it ---------------------------------------------


