"""Log 202: a community assignment of a regulator-gene network holds both sides.

Chinese Case 9 ("一群調控因子是一起管一群基因的") was read as analyze
community_assignment with entities [tf, gene]. CONDOR declares `gene` only, so
the reading had no candidate at all. The communities partition the analyzed
network's nodes -- its regulators and its genes -- so matching supports both;
CONDOR's declaration is unchanged, which keeps the specificity ranking intact.
"""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))



