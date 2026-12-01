"""Log 404 part 2: a blank verdict beside results the check found gets Log 397's second opinion.

heldout11 n11 VC4s-2 (candidate arm, replayed from the stored decision; nothing calls a model):
"find each community's core genes" came back blank beside communities credited to CONDOR, and no
second opinion was asked because the request as a whole was no gap. Part 1 (routing's workflows
listed as unconfirmed when the check read no result) was withdrawn on heldout12 (Log 404).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


RECORDED = json.loads((ROOT / "tests" / "log404_decisions.json").read_text())["decisions"]


