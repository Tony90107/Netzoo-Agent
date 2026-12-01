"""An exact match has to be the request's doing, not this system's preference.

When several capabilities remain compatible, `_specificity_score` prefers the
one carrying least beyond what was asked. That preference is often right, and it
was also being reported as an *exact* match -- so a trial where the model named
the dimension that actually separates the capabilities scored identically to one
where the harness broke the tie for it. Twenty-four of twenty-seven trials in
one round were the second kind and every one was recorded as fully correct.

The blunt rule -- never exact while more than one candidate remains -- was tried
in an earlier round and rejected, correctly: a `tf`-only request preferring
LIONESS-PANDA over LIONESS-PUMA is a real difference, because PUMA needs miRNA
priors the user does not have. The request did state `regulator_types` there.

So the line drawn here is narrower: the winner must beat the others on the
dimensions the request actually states. Preferences over dimensions it left
empty -- and over `guidance_predecessors`, which an outcome cannot speak to at
all -- may still order candidates, but can no longer certify the answer.

Both halves are pinned below. Losing the first makes the score meaningless
again; losing the second rebuilds the rule that was already rejected once.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    RequestedOutcome,
)


def outcome(**fields) -> RequestedOutcome:
    return RequestedOutcome(**{
        "operation": "infer", "artifact_type": "regulatory_network",
        "granularity": "aggregate", **fields,
    })


