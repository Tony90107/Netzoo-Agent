"""Log 184: listing an artifact's complete entity set restates the artifact."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


TASK = (
    "In data/blind-neutral/case-1/ I have expression, a motif table, and a protein-interaction "
    "table. I suspect one transcription factor is doing different amounts of work across samples "
    "even though its own mRNA barely changes. I'd like to know which regulators are more active "
    "in each sample, and see the regulatory relationships too."
)
SENTENCE = "I'd like to know which regulators are more active in each sample."


