"""Log 304 (CR1): the PANDA/OTTER/GIRAFFE conditions need their evidence words in the request."""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


TRIO = ["run_panda", "run_otter", "run_giraffe"]
GOAL = ("We want to estimate genome-wide regulatory strengths, capturing both the regulatory "
        "communication between TFs and target genes as well as cooperative complexes among TFs.")
# The 2026-10-02 request whose goal sentence was quoted for established_method.
LUNG = ("We just finished sequencing lung cancer tissue transcriptomes and have standard transcription "
        "factor motif binding sites alongside known protein-protein interaction maps. " + GOAL
        + " What framework should we use to build this network?")
GENERIC = [
    LUNG,
    "Our tumor RNA-seq comes with TF motif priors and a protein interaction map. We want to capture how "
    "TFs communicate with their target genes and how TFs cooperate in complexes. Which framework builds "
    "this network? Advice only.",
    "From our cohort's expression data plus motif and PPI priors, we want genome-wide TF-to-gene "
    "regulatory strengths in one network. What framework should we use? Advice only.",
    "Using standard motif and PPI priors with our tumor expression data, we want one genome-scale "
    "TF-to-gene regulatory network. Which framework fits? Advice only.",
]
T1 = ("I need one cohort-wide TF-to-gene regulatory network from my expression matrix, TF motif prior "
      "and PPI data (data/blind-neutral/case-2/). ")


