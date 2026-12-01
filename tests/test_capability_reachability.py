"""A capability the semantic prompt cannot describe can never be selected.

`run_condor` declared `granularities={"not_applicable"}`. An offline sweep of the
whole outcome ontology found exactly four outcomes that select CONDOR, and every
one of them needs `granularity="not_applicable"`. The semantic interpreter prompt
reserves that value for "a request with no scientific result at all" and requires
the canonical empty hypothesis (`operation=unknown`, `artifact_type=unknown`) to
carry it. The set of outcomes the prompt permits and the set that select CONDOR
were therefore disjoint: no model output could ever reach an exact match, which
is why `bipartite-communities` never got the workflow in either live full-corpus
round (`[]`, then `run_condor` only through a `partial_evidence` fallback).

This is the same defect family as the repair message that pinned a rejected
artifact with `const` -- a contradiction inside what the system itself publishes,
not a model failure. The fix names the single granularity a community assignment
really has: one partition of one network, not one per sample.

These tests pin the invariant generally, so the next capability that declares an
undescribable granularity fails here instead of silently going unreachable.
"""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import RequestedOutcome  # noqa: E402
from netzoo_agent_core.contracts.artifact_semantics import (  # noqa: E402
    ARTIFACT_SEMANTICS,
)
from workflow_registry import OUTPUT_CAPABILITIES  # noqa: E402


BIPARTITE_TASK = (
    "I already have a bipartite TF-to-gene regulatory network. Which workflow can "
    "partition its nodes into bipartite community modules? I am not asking to "
    "cluster patients or infer a new network. Please recommend a tool only."
)


def community_outcome(granularity: str) -> RequestedOutcome:
    return RequestedOutcome(
        operation="analyze",
        input_artifacts=["regulatory_network"],
        artifact_type="community_assignment",
        entity_types=["gene"],
        granularity=granularity,
    )


@pytest.mark.parametrize("action", sorted(OUTPUT_CAPABILITIES))
def test_no_capability_is_reachable_only_through_the_canonical_empty_outcome(action):
    """`not_applicable` belongs to a request with no scientific result at all.

    A runnable capability always produces a scientific artifact, so requiring
    that granularity to select it makes the capability undescribable.
    """
    assert "not_applicable" not in OUTPUT_CAPABILITIES[action].granularities


@pytest.mark.parametrize("artifact", sorted(ARTIFACT_SEMANTICS))
def test_no_artifact_ontology_permits_the_canonical_empty_granularity(artifact):
    granularities = ARTIFACT_SEMANTICS[artifact].granularities
    assert granularities is None or "not_applicable" not in granularities


