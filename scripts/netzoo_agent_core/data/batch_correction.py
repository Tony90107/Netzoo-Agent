"""ComBat-seq batch correction before a normalization (2026-12-06, user).

ComBat-seq (sva::ComBat_seq; Zhang, Parmigiani & Johnson 2020) fits a negative binomial model to a raw count matrix
and returns an adjusted count matrix (sva 3.58 help page: "counts: Raw count matrix"; value: "A gene x sample count
matrix, adjusted for batch effects"). So it runs first, on the raw counts, and the normalization (which also takes raw
counts) reads its output: ComBat-seq -> SNAIL / RLE / TMM / quantile / FPKM -> optional log2(x+1).

Checked on sva 3.58.0 (2026-12-06), and refused here before anything runs:
- one batch only ("contrasts can be applied only to factors with 2 or more levels");
- a batch with one sample ("ComBat-seq doesn't support 1 sample per batch yet");
- a condition confounded with batch ("The covariate is confounded with batch!").
Genes that are zero in every sample, or in every sample of one batch, come back unchanged; the output is integers.
Non-integer input is not refused by sva, but it is not what ComBat-seq models: values at or below 1 are left
unadjusted and the rest are matched to integer quantiles (checked 2026-12-06: TPM-like values up to 9.8 came back
with a largest value of 7), so a matrix with any non-integer value is refused here.
The condition to keep is the groups file (sample, group), the same file SNAIL reads.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

__all__ = ["COMBAT_LABEL", "batch_design_problems", "non_integer_problem", "run_combat_seq"]

COMBAT_LABEL = "ComBat-seq (sva)"


def non_integer_problem(counts: pd.DataFrame) -> str:
    """Why ComBat-seq cannot take this matrix, when it holds non-integer values; empty for integer counts."""
    values = counts.to_numpy(dtype=float)
    share = float(np.mean(values != np.round(values))) if values.size else 0.0
    if share == 0:
        return ""
    return (f"ComBat-seq models raw integer read counts (a negative binomial model), and {share:.0%} of this matrix's "
            "values are not integers. Estimated counts (RSEM, salmon) can be rounded to integers first and given "
            "again; TPM, FPKM, CPM or log values cannot be batch-corrected with ComBat-seq.")


def batch_design_problems(batches: pd.Series, groups: pd.Series | None) -> tuple[list[str], list[str]]:
    """Errors that would stop ComBat-seq, and notes on what it will do, for these per-sample batches and groups."""
    errors: list[str] = []
    sizes = batches.value_counts()
    notes = ["batches: " + ", ".join(f"{name} {count}" for name, count in sizes.sort_index().items())]
    if len(sizes) < 2:
        errors.append(f"ComBat-seq needs at least two batches; the batch file names one ({sizes.index[0]}).")
        return errors, notes
    single = sorted(str(name) for name, count in sizes.items() if count == 1)
    if single:
        errors.append(f"ComBat-seq needs at least two samples in every batch; {len(single)} batch(es) have one "
                      f"({', '.join(single[:5])}). Merge each with a batch processed alike, or leave its sample out.")
    if groups is None:
        notes.append("no groups file: ComBat-seq removes every difference between batches, including a biological "
                     "difference that lines up with them; give a sample-to-group file (condition) to keep it.")
        return errors, notes
    groups = groups.loc[batches.index]
    design = pd.concat([pd.Series(1.0, index=batches.index, name="intercept"),
                        pd.get_dummies(batches, prefix="batch", drop_first=True, dtype=float),
                        pd.get_dummies(groups, prefix="group", drop_first=True, dtype=float)], axis=1)
    if np.linalg.matrix_rank(design.to_numpy()) < design.shape[1]:
        shared = pd.crosstab(groups, batches)
        errors.append(
            "the sample groups are confounded with batch (groups by batch: "
            + "; ".join(f"{group}: " + ", ".join(f"{batch} {int(n)}" for batch, n in row.items() if n)
                        for group, row in shared.iterrows())
            + "), so ComBat-seq cannot tell a batch difference from a group difference. Batch correction needs "
            "batches that each hold more than one group, or groups spread over several batches.")
    else:
        notes.append(f"condition kept: {groups.nunique()} groups from the groups file are protected from the "
                     "batch adjustment.")
    return errors, notes


def run_combat_seq(counts: pd.DataFrame, batches: pd.Series, groups: pd.Series | None) -> tuple[pd.DataFrame, dict, str]:
    """ComBat-seq-adjusted counts, the record of the run, and its one-line summary (runs in the netzoo-combat R
    environment, `NETZOO_COMBAT_RSCRIPT`)."""
    rscript = os.environ.get("NETZOO_COMBAT_RSCRIPT", "/opt/conda/envs/netzoo-combat/bin/Rscript")
    script = Path(__file__).resolve().parents[2] / "combat_seq.R"
    with tempfile.TemporaryDirectory() as tmp:
        matrix, design = Path(tmp) / "counts.tsv", Path(tmp) / "design.tsv"
        output, record = Path(tmp) / "adjusted.tsv", Path(tmp) / "record.json"
        counts.to_csv(matrix, sep="\t", index_label="gene")
        table = pd.DataFrame({"sample": list(counts.columns), "batch": batches.loc[counts.columns].astype(str).values})
        if groups is not None:
            table["group"] = groups.loc[counts.columns].astype(str).values
        table.to_csv(design, sep="\t", index=False)
        result = subprocess.run([rscript, "--vanilla", str(script), str(matrix), str(design), str(output), str(record)],
                                capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "ComBat-seq failed")
        adjusted = pd.read_csv(output, sep="\t", index_col=0)
        adjusted.index = counts.index
        adjusted.columns = counts.columns
        summary = next((line for line in result.stdout.splitlines() if line.startswith("ComBat-seq")), "")
        return adjusted, json.loads(record.read_text()), summary
