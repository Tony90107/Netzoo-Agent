"""Do not demand evidence for a dimension the chosen artifact already fixes.

`missing_evidence` is the largest blocker in the live record -- 29 of the final
failures across 63 trials -- and 21 of those are `entity_type`. The artifact
involved is `sample_cluster_assignment`, whose ontology declares exactly one
legal entity set and one legal granularity. `outcome_consistency_issues` already
rejects any other value, so a separate evidence entry for it carries no
information: the artifact_type evidence is what justifies the choice.

This follows a rule the validator already applied to roles -- an entity named as
a regulator or target needs no second evidence entry -- and extends it to the
dimensions an artifact uniquely entails. Artifacts that permit several entities
or granularities are untouched, because there the value is a real choice.
"""
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))



TASK = ("我有一份癌症病患的體細胞突變矩陣，想把病患分成不同的亞型群組。")
MUTATION_TASK = TASK


def evidence(*pairs):
    return [{"dimension": dimension, "value": value, "source": "inferred",
             "rationale": "Entailed by the stated goal."} for dimension, value in pairs]


CLUSTER = {
    "operation": "analyze", "input_artifacts": ["mutation_matrix"],
    "artifact_type": "sample_cluster_assignment", "entity_types": ["sample"],
    "granularity": "aggregate",
}


# The same reasoning reaches one more dimension, and stops there. The request
# witnesses locate current inputs in the original text on their own -- that is
# what raises `missing_current_input` when the outcome omits one. Where a listed
# input is the artifact those witnesses independently confirmed as current, the
# grounding has already been checked against the request, so asking the model to
# prove it again adds nothing. An input the witnesses cannot see is a different
# matter: there the model's evidence is the only grounding available.


