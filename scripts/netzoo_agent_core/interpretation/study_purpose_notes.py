"""Say what each listed workflow gives toward the question the request states (Log 342).

Log 341 (minimal pairs): the same data with different purpose sentences got
the same reply. "Does the regulatory network change after treatment across
the cohort?" was answered like "one network summarizing all 48 samples";
"show that the treatment itself causes changes" got "These all fit"; and
"predict whether a new patient will respond" got "could not validate".

`study_purpose` reads the stated comparison design and kind of conclusion
from the request's words. This module adds to the reply, never to the
decision:

- a conclusion no registered workflow supports (causation, prediction) is
  said first, once, from ``UNSUPPORTED_CLAIMS``; a tie's "These all fit" lead
  then says what none of them can do;
- for any other stated conclusion, each listed workflow with a declared
  ``CLAIM_SUPPORT`` cell says what it gives toward it and the step after it,
  above the reply's question. A workflow without a cell says nothing: a
  missing declaration is never a gap (CC1, Logs 288-289);
- a candidate whose declared cell is "one_result" (Logs 365-368: one result
  for all the samples, asked about individuals) says so after the others, as
  a condition -- with one sample per individual it says nothing about one
  individual -- and names the per-sample workflows for the same data; when
  no listed workflow has an answering cell, that paragraph comes first, and a
  tie's lead names them;
- a semantic fallback on a request stating such a conclusion is answered with
  the gap instead of "could not validate".

Every sentence is the registry's; the only words from the request are its
own quoted sentence.
"""

from __future__ import annotations

from workflow_registry import ACTION_DEFINITIONS, CLAIM_SUPPORT, UNSUPPORTED_CLAIMS, ClaimSupport

from ..routing.study_purpose import StudyPurpose, study_purpose

__all__ = [
    "CLAIM_LABELS",
    "purpose_from_state",
    "one_result_cells",
    "claim_cells",
    "gap_claims",
    "question_claim",
]

# The question a stated conclusion asks, as a card point names it.
CLAIM_LABELS = {
    "group_difference": "whether the groups or time points differ",
    "individual_change": "which individuals change or stand out",
    "regulator_change": "which regulators change most",
}


def _name(action: str) -> str:
    definition = ACTION_DEFINITIONS.get(action)
    return definition.workflow if definition is not None else action


def _listed(decision) -> list[str]:
    """The workflows the reply presents, in the order it presents them."""
    advice = decision.advisory_recommendation
    return list(dict.fromkeys([
        *([advice.action] if advice is not None else []),
        *decision.recommended_actions, *decision.matched_actions, *decision.hypothesis_actions,
    ]))


def purpose_from_state(state, task: str) -> StudyPurpose:
    """This turn's verified study purpose (Log 355), or the word witnesses' reading.

    The study-purpose call writes it to state after routing; a state without it
    (a follow-up turn, a context without the call, an older session) falls back
    to the request's own words as read since Log 342.
    """
    entry = (state or {}).get("study_purpose")
    if not entry:
        return study_purpose(task)
    return StudyPurpose(entry.get("design"), entry.get("design_quote") or "",
                        tuple((claim, quote) for claim, quote in entry.get("claims") or ()))


def gap_claims(purpose: StudyPurpose) -> list[tuple[str, str]]:
    """(claim, quote) for each stated conclusion no registered workflow supports."""
    return [(claim, quote) for claim, quote in purpose.claims if claim in UNSUPPORTED_CLAIMS]


def question_claim(purpose: StudyPurpose) -> tuple[str, str] | None:
    """The first stated conclusion a registered workflow can work toward."""
    return next(((claim, quote) for claim, quote in purpose.claims if claim not in UNSUPPORTED_CLAIMS), None)


def claim_cells(decision, purpose: StudyPurpose) -> list[tuple[str, ClaimSupport]]:
    """Each listed workflow's declared cell for the question, when the request has one reading."""
    question = question_claim(purpose)
    if question is None or len(decision.outcome_hypotheses) > 1:
        return []
    claim, design = question[0], purpose.design or "*"
    cells = []
    for action in _listed(decision):
        cell = CLAIM_SUPPORT.get((action, claim, design)) or CLAIM_SUPPORT.get((action, claim, "*"))
        if cell is not None:
            cells.append((action, cell))
    return cells


def one_result_cells(decision, purpose: StudyPurpose) -> list[tuple[str, ClaimSupport]]:
    """The candidates whose declared cell is "one_result" for the question (Log 368).

    Only the workflows the reply offers as candidates (matched, hypothesis,
    advisory) -- not an aggregate named because its per-sample version "also
    produces" it (Log 366, T2).
    """
    advice = decision.advisory_recommendation
    offered = {*decision.matched_actions, *decision.hypothesis_actions, *([advice.action] if advice else [])}
    return [(action, cell) for action, cell in claim_cells(decision, purpose)
            if cell.level == "one_result" and action in offered]


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


