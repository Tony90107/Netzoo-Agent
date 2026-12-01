"""ROUND-07 (collab/ROUND-07-PLAN.md): a count the user left in doubt stays in doubt until the files or the user settle it.

G1: a count the reading wrote as one number whose words give another beside it ("two or ten samples") is kept as the
user's candidates, never as that number. G2: a stated count the doubt set aside is recorded as set aside. G3: the
expression file the request names answers a sample-count doubt -- only when its count is one of the candidates, and
only for a request asking one result.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))


KEY = "lioness_panda.per_sample_networks"
TASK = "Build a LIONESS-PANDA network for each sample in tumour_expression.tsv; it holds two or ten samples."
ASKED = "Build a LIONESS-PANDA network for each sample in tumour_expression.tsv"


# -- G1: side by side --------------------------------------------------------------------------------------------


# -- G2: the doubt is recorded as winning ---------------------------------------------------------------------------

PANEL_TASK = ("We want a separate miRNA-protein partial-correlation network for each of our 50 patients, from 300 "
              "serum miRNAs and a plasma proteomics panel. I don't remember whether the proteomics is the 200-protein "
              "targeted panel or the 2,000-protein discovery panel.")
PANELS = "the 200-protein targeted panel or the 2,000-protein discovery panel"


# -- G3: the named file answers -------------------------------------------------------------------------------------

def _expression(folder: Path, samples: int, name="tumour_expression.tsv") -> Path:
    rows = ["gene\t" + "\t".join(f"S{i}" for i in range(1, samples + 1))]
    rows += [f"G{g}\t" + "\t".join(str((g * i) % 7 + 0.5) for i in range(1, samples + 1)) for g in range(1, 6)]
    path = folder / name
    path.write_text("\n".join(rows) + "\n")
    return path


