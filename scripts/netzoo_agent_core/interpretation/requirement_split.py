"""M2 (2026-10-14): which words make a requirement of their own, so a part that cannot be done never takes the
doable part with it.

Final acceptance a24b, false refusals and silent omissions:
- MX10 "Run CONDOR ... to get TF-gene communities, and allow genes to sit in more than one community": the overlap,
  stated outside the ask's words, was applied to it (Log 412-413), so the communities were refused too. A condition
  on the result's form stated outside an ask's words is a requirement of its own -- heldout18 CK3-CK6's gold judges
  just that sentence -- and the ask keeps its own words' reading.
- MX02 "then put the per-sample networks into an interactive dashboard": the delivery holds the result's words, so
  it was dropped as part of the ask; a delivery is dropped only when it lies within an ask's words.
- S138 (P30) "Outputs can go to /registry/sambar_run1" was read as a delivery and refused; where result files are
  written is not one.
"""

from __future__ import annotations

import re


__all__ = [ "model_judged",]


def model_judged(reason: str) -> bool:
    """Whether the reason is a condition-check answer (`unmet`), not one code derived from a contract."""
    return re.match(r'^\S+ does not meet "', reason) is not None


"""Conditions on the result's form; the others (data unit, matched samples) are facts about the user's data, and
rule a workflow out for every ask they concern."""


def _within(inner: tuple[int, int], outer: tuple[int, int]) -> bool:
    return outer[0] <= inner[0] and inner[1] <= outer[1]


"""A one-level folder written with its trailing slash ("glioma_out/"); `_DIRECTORY_TOKEN` needs two levels."""


