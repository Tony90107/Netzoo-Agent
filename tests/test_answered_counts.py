"""answered-counts-2026-10-29: a count the user answered is applied even when the turn's re-reading drops the doubt
(ad1 j6 X22); a wait still settles as before; several credited results are left alone."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))



TASK = ("We have 100 breast tumors with 400 transcript features and a metabolite panel measured on the same tumors, "
        "and we want LIONESS-DRAGON networks for every tumor. I don't know yet whether the metabolomics core used "
        "their 150-metabolite panel or their 400-metabolite panel.")
DOUBT = "I don't know yet whether the metabolomics core used their 150-metabolite panel or their 400-metabolite panel."


