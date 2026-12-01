"""Core decision spec, phase 5b (section 13.3): a count the request gives as candidates, judged in code.

Rounds p2-p4c C45 ("I don't remember whether the proteomics we got back is the 200-protein targeted panel or the
2,000-protein discovery panel"): the check read the 300 miRNAs only, so LIONESS-DRAGON was credited, and the fact
agent asked about the data's format. Code can judge each candidate: 500 features fit LIONESS-DRAGON's 20,000,000
values, 2,300 give 132,192,500. Each candidate is fitted with `method_fitting` (the limits are `workflow_conditions`'
alone); only when the workflows that can run differ does the result wait on it, with each candidate's outcome --
verified, so said with the question. Counts only: candidate setting values are not here (spec 13.6).
"""

from __future__ import annotations


__all__ = [ "count_outcome_lines", "count_question",]

_LABEL = {"sample_count": "samples", "feature_count": "features"}


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def count_question(item) -> str:
    """The question of a candidate count (a requirement or a fact): which of the user's numbers is right."""
    return f"Which of these is right: {_names([f'{int(value):,}' for value in item.outcomes])}?"


def count_outcome_lines(outcomes: dict[str, list[str]], notes: dict[str, str]) -> list[str]:
    """What each candidate leads to, from the workflow names code fitted it to and the limit that removed a credit."""
    lines = []
    for value, names in outcomes.items():
        number = f"{int(value):,}"
        if not names:
            lines.append(f"{number}: no registered workflow can do this as asked"
                         + (f" -- {notes[value]}" if value in notes else ""))
        else:
            lines.append(f"{number}: {_names(names)} can do this" + (f" ({notes[value]})" if value in notes else ""))
    return lines


