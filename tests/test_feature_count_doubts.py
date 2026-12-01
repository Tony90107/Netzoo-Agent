"""feature-count-doubts (2026-10-28): a feature count the user gives as candidates, typed `feature_count` in
`unknown_facts`, is judged in code like `count_alternatives` (j2 Q42, j3 R35 shapes)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))



def _doubt(quote, values, about="feature_count", kind="choices"):
    return {"about": about, "quote": quote, "count_kind": kind, "count_values": list(values)}


