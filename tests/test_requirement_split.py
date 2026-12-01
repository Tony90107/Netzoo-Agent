"""M2 A (2026-10-14): a part that cannot be done is a requirement of its own and never takes the doable part with it.

Final acceptance a24b: MX10's overlapping communities refused CONDOR's communities too; MX02's dashboard was dropped
because it named the result; S138's output folder was refused as a delivery. Also the open items M1 left: settings a
request gives for one of several results, and the settings rules that held only in the executors.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))




MX10 = ("Run CONDOR on our thresholded OTTER edge list otter_edges.csv (positive weights only) to get TF-gene "
        "communities, and allow genes to sit in more than one community.")


MX02 = ("Run LIONESS-PANDA on the 80 sarcoma samples with our motif and PPI priors, then put the per-sample networks "
        "into an interactive dashboard the clinicians can browse.")


# --- a24b MX03 / MX09: what an ask adds to a result it also names on its own ---------------------------------------

MX03 = ("We'd like a DRAGON network between the proteome and the transcriptome of our 64 matched tumours, and please "
        "fold the metabolome from the same tumours into the same model as a third layer.")
MX09 = ("We want a network of TFs and miRNAs regulating genes in our 72 hepatoblastoma samples (expression, motif prior "
        "with miRNA edges, miRNA list and PPI are ready), with the lncRNAs added as a third regulator class in the same "
        "network using our lncRNA-target predictions.")


def _adds(*items):
    return [{"quote": quote, "adds": kind} for quote, kind in items]


# --- a24b N35 / MX14: a requirement in the asking sentence, outside the ask's words --------------------------------

N35 = ("Build a PUMA network in which the miRNA-gene edge weights are driven by our matched small-RNA-seq miRNA "
       "expression levels in the same 80 samples.")


# --- live m2b P30: the backup model's provider takes at most 1,000 enum values per schema ----------------------------


