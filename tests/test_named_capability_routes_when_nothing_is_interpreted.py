"""Naming a registered method is a fact about the request, not a guess about it.

`Run PANDA using these three local files:` -- with three valid PANDA inputs
attached -- reached no workflow on every version measured: 6 of 6 trials on this
branch, 4 of 4 on `main`, and 4 of 4 on the 2026-09-07 commit that removed the
lexical fallback, most of those surfacing as the user-visible validation error
(Log 121).

The cause is that the outcome vocabulary has no dimension for a method name. The
interpreter's only self-consistent reading of a request that states a tool and
no scientific goal is every dimension `unknown` with `granularity` set to
`not_applicable` -- which is precisely how this system encodes "out of scope".
So `Run PANDA` was read as "NetZoo cannot do this", and it validated, because a
contract that checks whether asserted values are cited cannot object to a
reading that asserts nothing.

The narrow claim being pinned: **when the request asserts nothing else, an
explicitly written registered label is the only fact present, and it decides.**
That is a lookup, not the phrase-count guess removed in `15cbaad` -- the label
is matched on word boundaries against the registry after historical clauses are
stripped. The scope limits below are what keep the distinction real: a name in a
finished-work clause still loses, and a typed outcome that contradicts the name
still wins.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import (  # noqa: E402
    OutcomeEvidence, OutcomeHypothesis, RequestedOutcome,
)

RUN_PANDA = (
    "Run PANDA using these three local files:\n"
    "/work/tests/fixtures/manual_tests/input_identification/random_names_valid/alpha_17.tsv\n"
    "/work/tests/fixtures/manual_tests/input_identification/random_names_valid/blue_note.csv\n"
    "/work/tests/fixtures/manual_tests/input_identification/random_names_valid/fragment_03.txt"
)


def nothing_interpreted() -> list[OutcomeHypothesis]:
    """The reading a live round actually returns for that request, verbatim.

    Recorded six times out of six: one hypothesis, every dimension unknown,
    `granularity` `not_applicable`, `unresolved_dimensions` empty, and a single
    explicit evidence entry citing the request in support of `operation` being
    unknown.
    """
    return [OutcomeHypothesis(
        outcome=RequestedOutcome(
            operation="unknown", input_artifacts=[], artifact_type="unknown",
            entity_types=[], display_entities=[], regulator_types=[],
            target_types=[], selection_tags=[], granularity="not_applicable",
            unresolved_dimensions=[],
        ),
        confidence=1.0,
        evidence=[OutcomeEvidence(
            dimension="operation", value="unknown", source="explicit",
            text_span="Run PANDA using these three local files",
            rationale="The user requests to run PANDA, which is an execution request.",
        )],
    )]


# --- N1: the defect ------------------------------------------------------------


# --- N2: the name must still lose in a finished-work clause --------------------


# --- N3: a stated outcome still outranks a name --------------------------------


