"""One verdict per requirement decides which workflow the reply offers (Logs 405, 409).

Routing and the capability check read the request independently. Until Log 409 the
check wrote only the "What I understood" lines, and the body, the card and the next
step followed routing, so the two could name different workflows for the same words.

Log 405 (heldout12 b12 KP2, 6 of 6): routing fell back to BONOBO for "a p-value for
each edge" while the check credited DRAGON; the reply said "available from DRAGON"
above "Fallback recommendation: BONOBO". Across n11 and b12 every turn where routing
made no claim and a confirmed check credited one workflow for every result had the
check right (12 of 12), so that workflow became the match.

Log 409 widens the same rule to every conflict, using the five labelled rounds (856
sessions). Where routing's exact match or tie and the check's credit named disjoint
workflows, the check was right 17 times and routing 2 (recent arms: 7 to 0). Examples:
- heldout15 PS1/PS3 "per-patient TF targeting scores": "available from LIONESS-PANDA",
  "Selected path: GIRAFFE".
- MX6: PANDA, then GIRAFFE.
The results the check found unavailable no longer block the rule (MX2: a per-sample
two-layer network credited to LIONESS-DRAGON beside per-sample p-values nothing
gives, under "Fallback recommendation: DRAGON"); they stay reported as unavailable.

Routing's offer stands when:
- it is the upstream step of a credited workflow, or the reverse (heldout11 VM4s:
  "modules" from expression is PANDA, then CONDOR);
- the user named the workflow;
- the two share any workflow;
- the check credited more than one workflow for the results.

Routing's typed reading of the result goes with its match. When the adopted workflow
does not produce that reading, the reading is dropped, so the reply describes what
the workflow produces instead. Before, heldout15 PS1-1 (already under Log 405) said
"Your question asks for a cohort-level TF activity matrix. **LIONESS-PANDA** fits
that result and scale."
"""

from __future__ import annotations

from workflow_registry import OUTPUT_CAPABILITIES

from ..capability_sheet import entry

__all__ = [ "checked_match", "credited_workflows"]

_CLAIMS = ("exact", "ambiguous")


def credited_workflows(check) -> list[str] | None:
    """The workflows that deliver every result the check found available, in the first one's order.

    None when no result was found available, or one was read two ways (`partial`) or with
    no delivering entry; results found unavailable are left out (they stay gaps).
    """
    common = None
    for item in check.results():
        if item.status == "not_available":
            continue
        if item.status not in ("available", "with_step") or not item.delivered_by:
            return None
        actions = list(dict.fromkeys(entry(key).action for key in item.delivered_by if entry(key).action))
        common = actions if common is None else [action for action in common if action in actions]
    return common


def _chained(one: str, other: str) -> bool:
    """Whether one workflow's output is the other's registered input (a two-step answer)."""
    return any(target in (capability.handoff_targets if (capability := OUTPUT_CAPABILITIES.get(source)) else ())
               for source, target in ((one, other), (other, one)))


