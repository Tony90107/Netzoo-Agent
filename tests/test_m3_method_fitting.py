"""Round m3 fixes (2026-10-15): methods questions meet M1's method rules, and a verified setting is not judged twice.

Round m3 (`docs/research-log/m3-clarification-2026-10-15/RESULTS.md`): all 9 false accepts had no result row. "Can
LIONESS-PANDA run for exactly two expression samples ...?" and its kind were read as questions about the methods, and
the data size they state had no request-level field, so the sample minimums, SAMBAR's clustering limit and the
LIONESS-DRAGON cap never applied; "keep save_pvals=true but set sparsify=false" broke a rule the registry records but the
check never read. Among the false refusals, P08's "set cluster=false" -- already read as SAMBAR.cluster=false -- was
answered "violates" by the free-text condition check, and MX12's learning rate, which GIRAFFE cannot take, refused the
two results asked apart from it. Each test gives the check the reading recorded in round m3, plus the request-level
count the new contract asks for where the fix needs it (`docs/research-log/m3-method-fitting-2026-10-15`).
"""

from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))




def _settings(*items):
    return [{"name": name, "quote": quote, "value_quote": value} for name, quote, value in items]


# --- 1. A methods question is held to the method rules -----------------------------------------------------------

N03 = "Can LIONESS-PANDA run for exactly two expression samples if collecting more samples is prohibited?"
N15 = "Can BONOBO run on exactly two total samples when no background samples can be supplied?"


N28 = "Can SAMBAR run with kmin=2 and kmax=9 on exactly six mutation samples while preserving kmax=9?"


K05 = ("Previous NetZoo goal: Set BONOBO sparsify=true and save_pvals=true for valid expression inputs.\n"
       "User follow-up: Revision: keep save_pvals=true but set sparsify=false. Preserve that exact combination.")


N26 = "Run LIONESS-DRAGON with 100 samples and 1000 total features, keeping every pair for every sample in one run."


# --- 2. A verified typed setting is not judged again by the free-text condition check ------------------------------

P08 = ("Can SAMBAR return pathway mutation scores without assigning tumor clusters? Our sarcoma mutation CSV, positive "
       "exon lengths, single-line cancer gene list and GMT have overlapping genes; set cluster=false.")
P08_ASK = "Can SAMBAR return pathway mutation scores without assigning tumor clusters?"


# --- 2b. A setting no credited workflow can use, stated in a clause of its own, limits only itself ------------------

MX12 = ("Run GIRAFFE with all validated priors to produce signed R and sample-varying TFA, and use an exposed custom "
        "optimizer learning rate of 0.009.")


C13 = "Run OTTER on expr_t2d_islets.tsv, seed_W.tsv and ppi_tf.tsv with lam set to 1.5, so co-expression gets even more weight than PPI."


F6 = ("Please build LIONESS-PANDA networks for our 40 liver samples with an edge sparsity threshold of 0.3 applied "
      "inside the method; motif and PPI files are ready.")


