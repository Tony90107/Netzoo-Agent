#!/usr/bin/env python3
"""Run RLE (DESeq2), TMM (edgeR), quantile (preprocessCore) or FPKM (edgeR) normalization and record it.

The inputs are checked with the same contract as SNAIL; ``normalize_counts.R`` runs in the image's separate R
environment (``NETZOO_RSCRIPT``, default ``/opt/conda/envs/netzoo-r/bin/Rscript``). Writes the normalized
gene-by-sample matrix and ``<output>.normalization.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from netzoo_agent_core.data.normalization import (
    LOG_TRANSFORMS,
    METHOD_LABELS,
    apply_log_transform,
    load_normalization_inputs,
    normalization_record_path,
)

R_METHODS = ("rle", "tmm", "quantile", "fpkm")


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run RLE, TMM, quantile or FPKM normalization in R.")
    parser.add_argument("-m", "--method", required=True, choices=R_METHODS)
    parser.add_argument("-e", "--expression", required=True)
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("-l", "--lengths", default="", help="gene-lengths file (FPKM only)")
    parser.add_argument("-b", "--batch", default="", help="sample-to-batch file: ComBat-seq first (2026-12-06)")
    parser.add_argument("-g", "--groups", default="", help="ComBat-seq's condition to keep (with --batch only)")
    parser.add_argument("--log-transform", default="", choices=("", *LOG_TRANSFORMS),
                        help="take log(x+1) (log1p) or log2(x+1) (log2p1) of the normalized values")
    args = parser.parse_args()

    inputs = load_normalization_inputs(args.expression, args.output, args.groups if args.batch else "", args.method,
                                       args.lengths, args.batch)
    if inputs.errors:
        for error in inputs.errors:
            print(f"error: {error}", file=sys.stderr)
        return 2
    batch_record, batch_summary = None, ""
    if inputs.batches is not None:  # ComBat-seq on the raw counts; the method normalizes its adjusted counts
        from netzoo_agent_core.data.batch_correction import run_combat_seq

        try:
            inputs.expression, batch_record, batch_summary = run_combat_seq(inputs.expression, inputs.batches,
                                                                            inputs.groups)
        except RuntimeError as error:
            print(f"error: ComBat-seq failed: {error}", file=sys.stderr)
            return 2
        batch_record.update({"batch_file": str(inputs.batch_path), "batch_sha256": checksum(inputs.batch_path),
                             "groups_file": str(inputs.groups_path) if inputs.groups_path else None})

    output = inputs.output_path
    output.parent.mkdir(parents=True, exist_ok=True)
    rscript = os.environ.get("NETZOO_RSCRIPT", "/opt/conda/envs/netzoo-r/bin/Rscript")
    script = Path(__file__).with_name("normalize_counts.R")
    with tempfile.TemporaryDirectory() as tmp:
        # R reads the checked matrix, so the gene and sample labels are the ones the checks saw.
        matrix = Path(tmp) / "counts.tsv"
        inputs.expression.to_csv(matrix, sep="\t", index_label="gene")
        r_record = Path(tmp) / "record.json"
        extra = []
        if inputs.lengths is not None:
            # The checked lengths, one per expression gene in the matrix's order.
            lengths = Path(tmp) / "lengths.tsv"
            inputs.lengths.rename("length").to_csv(lengths, sep="\t", index_label="gene")
            extra = [str(lengths)]
        result = subprocess.run(
            [rscript, "--vanilla", str(script), args.method, str(matrix), str(output), str(r_record), *extra],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            print(result.stderr.strip() or result.stdout.strip(), file=sys.stderr)
            return result.returncode
        record = json.loads(r_record.read_text())

    log_label = None
    if args.log_transform:
        try:
            log_label = apply_log_transform(output, args.log_transform)
        except ValueError as error:
            output.unlink(missing_ok=True)
            print(f"error: {error}", file=sys.stderr)
            return 2
        record["scale"] = f"{record.get('scale', 'normalized')}, then {log_label}"
    record["batch_correction"] = batch_record
    record["log_transform"] = args.log_transform or None
    record["log_pseudocount"] = 1 if args.log_transform else None
    record.update({
        "method_label": METHOD_LABELS[args.method],
        "expression_file": str(inputs.expression_path),
        "expression_sha256": checksum(inputs.expression_path),
        **({"gene_lengths_file": str(inputs.lengths_path), "gene_lengths_sha256": checksum(inputs.lengths_path)}
           if inputs.lengths_path is not None else {}),
        "output_file": str(output),
        "output_sha256": checksum(output),
    })
    normalization_record_path(output).write_text(json.dumps(record, indent=2) + "\n")
    print((batch_summary + "\n" if batch_summary else "") + result.stdout.strip()
          + (f" Then {log_label}." if log_label else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
