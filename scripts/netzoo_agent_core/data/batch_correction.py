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

__all__ = ["COMBAT_LABEL", "batch_design_problems", "non_integer_problem", "run_combat_seq", "label_column",
           "sheet_columns", "batch_variance", "variance_line", "correct_batches", "BATCH_COLUMN_NAMES", "GROUP_COLUMN_NAMES"]

COMBAT_LABEL = "ComBat-seq (sva)"

# A sample sheet (2026-12-10, user): a table with a header row, the sample names in its first column and one column per
# sample property. The batch and the condition are read from the column the request names, else from the one column
# whose header is a batch word (or a condition word): never guessed from the values.
BATCH_COLUMN_NAMES = frozenset({
    "batch", "batches", "batchid", "seqbatch", "sequencingbatch", "librarybatch", "processingbatch", "run", "runid",
    "seqrun", "sequencingrun", "plate", "plateid", "lane", "flowcell", "center", "centre", "site", "lab",
})
GROUP_COLUMN_NAMES = frozenset({
    "group", "groups", "condition", "conditions", "treatment", "status", "disease", "diseasestatus", "phenotype",
    "tissue", "celltype", "genotype", "class",
})


def _column_key(name: str) -> str:
    return "".join(ch for ch in str(name).casefold() if ch.isalnum())


def sheet_columns(path: Path) -> list[str] | None:
    """The property columns of a sample sheet (a header row and three or more columns; the first holds the samples),
    or None for any other file, including the plain two-column (sample, label) file with no header."""
    try:
        table = pd.read_csv(path, sep="\t", header=None, dtype=str, nrows=1)
    except Exception:  # noqa: BLE001
        return None
    if table.shape[1] < 3:
        return None
    return [str(value).strip() for value in table.iloc[0, 1:]]


def label_column(columns: list[str], kind: str, named: str = "") -> tuple[str | None, str]:
    """The sheet column holding the batch (kind "batch") or the condition (kind "group"), and why none when none:
    the column the request names, else the one column whose header is a batch (condition) word."""
    if named:
        found = [column for column in columns if _column_key(column) == _column_key(named)]
        if found:
            return found[0], ""
        return None, f"the sample sheet has no column {named!r} (columns: {', '.join(columns)})."
    words = BATCH_COLUMN_NAMES if kind == "batch" else GROUP_COLUMN_NAMES
    found = [column for column in columns if _column_key(column) in words]
    if len(found) == 1:
        return found[0], ""
    setting = "batch_column" if kind == "batch" else "group_column"
    if found:
        return None, (f"the sample sheet has several {kind} columns ({', '.join(found)}); name the one to use "
                      f"({setting}=<column>).")
    return None, (f"no column of the sample sheet is named as a {kind} column (columns: {', '.join(columns)}); name "
                  f"the one to use ({setting}=<column>).")


def batch_variance(counts: pd.DataFrame, batches: pd.Series, groups: pd.Series | None = None,
                   n_pcs: int = 5) -> dict:
    """How much of the samples' variation lines up with batch (and with the groups) along the top principal
    components of log2(CPM + 1): for each component, the share of variance it carries times the R^2 of a one-way
    ANOVA of its scores on the labels, summed. A diagnostic of what the batches explain, not a test."""
    values = counts.to_numpy(dtype=float)
    depth = values.sum(axis=0)
    depth[depth == 0] = 1.0
    logged = np.log2(values / depth * 1e6 + 1.0)
    logged = logged[logged.std(axis=1) > 0]
    samples = list(counts.columns)
    if logged.shape[0] < 2 or len(samples) < 3:
        return {}
    centered = (logged - logged.mean(axis=1, keepdims=True)).T  # samples x genes
    left, singular, _ = np.linalg.svd(centered, full_matrices=False)
    scores = left * singular
    share = singular**2 / float((singular**2).sum())
    k = min(n_pcs, len(samples) - 1, len(share))

    def explained(labels: pd.Series) -> tuple[float, list[float]]:
        codes = labels.loc[samples].astype(str).to_numpy()
        r2 = []
        for index in range(k):
            pc = scores[:, index]
            total = float(((pc - pc.mean()) ** 2).sum())
            between = sum(float((codes == level).sum()) * (pc[codes == level].mean() - pc.mean()) ** 2
                          for level in np.unique(codes))
            r2.append(between / total if total > 0 else 0.0)
        return float(sum(share[i] * r2[i] for i in range(k))), r2

    batch_share, batch_r2 = explained(batches)
    result = {"pcs": k, "pcs_variance": round(float(share[:k].sum()), 4), "batch_share": round(batch_share, 4),
              "batch_r2_pc1": round(batch_r2[0], 4)}
    if groups is not None:
        group_share, group_r2 = explained(groups)
        result.update({"group_share": round(group_share, 4), "group_r2_pc1": round(group_r2[0], 4)})
    return result


def variance_line(before: dict, after: dict | None = None) -> str:
    """The diagnostic as one line: batch's (and the groups') share of the variance, before and after ComBat-seq."""
    if not before:
        return ""

    def part(numbers: dict, key: str) -> str:
        return f"{numbers[key]:.0%}"

    k = before["pcs"]
    line = f"batch explains {part(before, 'batch_share')} of the variance"
    if after:
        line += f" before ComBat-seq and {part(after, 'batch_share')} after"
    if "group_share" in before:
        line += f"; the groups explain {part(before, 'group_share')}"
        if after and "group_share" in after:
            line += f" before and {part(after, 'group_share')} after"
    return line + (f" (top {k} principal components of log2(CPM+1), which carry "
                   f"{before['pcs_variance']:.0%} of all variance)")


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


def correct_batches(inputs, checksum) -> tuple[dict, str]:
    """Run ComBat-seq on the loaded inputs (replacing `inputs.expression` with the adjusted counts) and return the
    record and the summary both normalization runners write: the batch and sample-sheet files, the columns read, and
    the batches' share of the variance before and after (2026-12-10). Raises RuntimeError when ComBat-seq fails."""
    before = inputs.batch_variance
    inputs.expression, record, summary = run_combat_seq(inputs.expression, inputs.batches, inputs.groups)
    after = batch_variance(inputs.expression, inputs.batches, inputs.groups) if before else {}
    record.update({
        "batch_file": str(inputs.batch_path), "batch_sha256": checksum(inputs.batch_path),
        "batch_column": inputs.batch_column or None,
        "groups_file": str(inputs.groups_path) if inputs.groups_path else None,
        "group_column": inputs.group_column or None,
        "variance_before": before or None, "variance_after": after or None,
    })
    if before and after:
        summary += f"\nBatch diagnostic: {variance_line(before, after)}."
    return record, summary
