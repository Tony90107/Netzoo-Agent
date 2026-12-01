"""Logs 331 and 335: Test 4 and Test 8 replies from the r5 and r6 rounds, rendered from the recorded decisions.

Test 4 titled its reading "RNA-seq", listed six workflows with every premise
and formula, and gave the single-cell advice after its question. Test 8's
"What you asked about" answered "how can we directly quantify this
differential modular structure between the two networks?" with CONDOR's core
scores. All display: the decisions are the recorded ones.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))


OUT = ROOT / "tests" / "fixtures" / "logs" / "test10-2026-10-03" / "out"
RECORDED = json.loads((OUT / "r5-decisions.json").read_text())


# -- r6 (Log 335) ----------------------------------------------------------------

R6 = json.loads((OUT / "r6-decisions.json").read_text())


# -- r7 (Log 339) ----------------------------------------------------------------

R7 = json.loads((OUT / "r7-decisions.json").read_text())


