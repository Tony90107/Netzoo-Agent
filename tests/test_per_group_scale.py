"""per-group-scale-2026-10-29 (j6 X30): "one TF-to-gene network per stage, each built from all 12 samples of that
stage" is one aggregate result per group -- its own scale value, credited to aggregate workflows. Plus jev-guard's
opposite direction for settled-answers: a bound form answer that rules a workflow out still refuses it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))



OTTER, LIONESS = "otter.tf_gene_network", "lioness_panda.per_sample_networks"


TASK = "Run CONDOR on our TF-gene edge list to find modules."
QUOTE = "Run CONDOR on our TF-gene edge list to find modules."
REPLY = "A gene may belong to several modules at once."


