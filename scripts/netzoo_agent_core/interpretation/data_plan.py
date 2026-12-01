"""The turn's data-needs plan (plan item 5, Log 383).

Log 382 traced the user-visible failures of Logs 379-381 to shared causes.
Two of them are here:
- Whether to ask about data was decided by each renderer under its own
  preconditions: network results only, a reply-kind whitelist, an
  alternative must exist, no listed workflow may run on the stated data. In
  the current system that accounted for 46 of 89 failures, and each round's
  fix moved them to the next unguarded path.
- What data the question needs was inferred from the workflows routing
  listed, so a routing miss carried straight into the reply (16 of 89).

The plan reads the need from the question itself: the study purpose's quoted
questions, and the routing reading only when no question was quoted. It
reads the possession from the data-facts reading (Logs 376, 380, 381), or the
request's words when nothing read it. It decides once what the reply asks and
says. Every reply renders the plan; `with_data_plan` adds whatever a
renderer left out.
"""

from __future__ import annotations

import re



__all__ = [
    "KIND_FIELDS",
]


_QUOTED = re.compile(r'"[^"]*"|“[^”]*”')


def _questions(task: str) -> list[str]:
    """The request's own questions: sentences ending in "?", quoted text left out."""
    unquoted = _QUOTED.sub(" ", task or "")
    return [part.strip() for part in re.split(r"(?<=[.?!])\s+", unquoted) if part.strip().endswith("?")]


KIND_FIELDS = {"tf_priors": ("motif_file", "ppi_file"), "mirna": ("mirna_file",)}


_POSSESSION = re.compile(r"\bdo you (?:also |already )?have\b", re.I)
_KIND_WORDS = {"tf_priors": re.compile(r"motif|\bPPI\b|protein[- ]protein|protein interaction", re.I),
               "mirna": re.compile(r"\bmi(?:cro)?[- ]?RNA", re.I)}


def _asks(text: str, kind: str) -> bool:
    return any(_POSSESSION.search(part) and _KIND_WORDS[kind].search(part)
               for part in re.split(r"(?<=[.?!])\s+|\n+", text) if part.rstrip('")\'*').endswith("?"))


