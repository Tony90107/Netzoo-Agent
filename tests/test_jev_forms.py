"""jev-forms-2026-10-27 (ROUND.md): Jev's second read of time_model, spatial and input_network."""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "not_stated", "regulator_kinds": [],
         "needs_sign": False, "input_network": "none", "group_membership": "not_about_groups",
         "time_model": "not_dynamic", "spatial": "not_spatial", "asked_as": "request"}
CONDOR = ("Please run CONDOR on it to find communities of transcription factors and their target genes.")
DRAGON = "Take the DRAGON edge list of microbes against metabolites and run CONDOR on it so I get communities."
TIME = ("I'd like to estimate transcription factor activity in each of our 30 yeast stress time-course samples and "
        "see which TFs activate or repress which genes.")
LAGGED = ("We want a dynamic model of how each TF's activity evolves from one visit to the next.")


USER_SAYS_NOTHING = {("time_model", "time-course"): {"dynamic": 0.0, "separate": 0.99},
                     ("input_network", "transcription"): {"regulator_gene": 1.0},
                     ("group_membership", "transcription"): {}}
USER_SAYS_IT = {("time_model", "dynamic model"): {"dynamic": 1.0},
                ("input_network", "DRAGON"): {"gene_gene": 0.83, "other": 0.17}}


class SimpleCheck:
    def __init__(self, row):
        self.row = row

    def needed_facts(self):
        return [self.row]


