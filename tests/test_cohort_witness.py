"""Log 315: "a handful" or "dozens" must be the user's own words, never a mapped number.

User decision 2026-09-27 #3 (reconfirmed 2026-10-02): the agent does not map a
sample count to few or many. Recorded: after Test 2's "Only expression data"
the recommender claimed cohort_size:many from a sentence with no count at all.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


PER_SAMPLE_COEXPRESSION = ["run_lioness_coexpression", "run_bonobo"]
T2_FOLLOW_UP = (
    "Previous NetZoo goal: We have microarray expression profiles from 40 heart failure patients with highly "
    "heterogeneous clinical presentations. A single population-level network would average away individual "
    "differences, but each patient contributed only one tissue biopsy, so a per-patient correlation cannot be "
    "computed. How can we reconstruct a separate regulatory network for each patient from this cohort?\n"
    "User follow-up: I only have expression data. One gene-gene co-expression network per sample (genes only, "
    "no regulator roles) is fine."
)


