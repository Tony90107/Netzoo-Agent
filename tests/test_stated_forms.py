"""stated-forms-2026-11-19: spatial and a pooled per-group scale corrected from the request's own words."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))


REGIONS = ("We ran spatial transcriptomics on four sections of human cortex and summed the spots into 32 annotated "
           "regions, so I have a gene-by-region matrix. I'd like a co-expression network for each region on its own.")
REGION_QUOTE = "I'd like a co-expression network for each region on its own."
NEIGHBOURS = ("We have 2,500 Visium spots with coordinates. I want a co-expression network for each spot that borrows "
              "information from its neighbouring spots.")
NEIGHBOUR_QUOTE = "I want a co-expression network for each spot that borrows information from its neighbouring spots."
POOLED = ("We harvested leaves at 0, 6, 24 and 72 hours, five replicates per time point. I'd like a separate aggregate "
          "PANDA network for each time point, built on the same genes and priors.")
POOLED_QUOTE = "I'd like a separate aggregate PANDA network for each time point, built on the same genes and priors."
EACH = "For each of our 40 patients I want that patient's own TF-to-gene network, and then compare the two arms."
EACH_QUOTE = "For each of our 40 patients I want that patient's own TF-to-gene network"


