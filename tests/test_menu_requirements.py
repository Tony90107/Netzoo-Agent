"""Closed-menu phase 1b, step 1: the requirement contract check.

No model calls: each workflow's contract text, the (requirement, candidate) pairs, the strict schema, and the rule that
met or contradicted stands only on a clause verbatim in that workflow's contract.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


OTTER_CLAUSE = "Non-convex objective; netZooPy takes fixed gradient steps."
BONOBO_TASK = "We want a gene co-expression network for each of our 9 biopsies, with a p-value for every edge."


