"""Allow-listed normalization adapter: checks inputs here, runs the method in its own process.

SNAIL runs with PySNAIL (``run-pysnail``); RLE, TMM, quantile and FPKM run with DESeq2, edgeR and preprocessCore
in the image's separate R environment (``run-normalize-r``).
"""

from __future__ import annotations

from .command import _run_command
from .contracts import tool
from .data.normalization import LOG_TRANSFORMS, METHOD_LABELS, normalization_input_report, normalization_record_path

__all__ = ["normalize_expression"]


@tool
def normalize_expression(
    expression_file: str,
    output_file: str,
    groups_file: str = "",
    snail_aggregation: str = "median",
    normalization_method: str = "snail",
    gene_lengths_file: str = "",
    log_transform: str = "",
    log_choice: str = "",
    batch_file: str = "",
    batch_column: str = "",
    group_column: str = "",
) -> str:
    """Normalize a count-scale gene-by-sample matrix: SNAIL, RLE (DESeq2), TMM (edgeR), quantile or FPKM (edgeR);
    `log_transform` log1p or log2p1 then takes log(x+1) or log2(x+1) of the normalized values."""
    report, inputs_ok, inputs = normalization_input_report(
        expression_file, output_file, groups_file, snail_aggregation, normalization_method, gene_lengths_file,
        log_transform, batch_file, batch_column, group_column,
    )
    if not inputs_ok:
        label = METHOD_LABELS.get(normalization_method, "Normalization")
        return f"{label} normalization input validation failed; no command was executed.\n\n" + report
    output_path = inputs.output_path
    if normalization_method == "snail":
        command = ["run-pysnail", "-e", str(inputs.expression_path), "-o", str(output_path), "-m", snail_aggregation]
        if inputs.groups_path is not None:
            command.extend(["-g", str(inputs.groups_path)])
            if inputs.group_column:  # 2026-12-10: the sample sheet's condition column
                command.extend(["--group-column", inputs.group_column])
    else:
        command = ["run-normalize-r", "-m", normalization_method, "-e", str(inputs.expression_path), "-o", str(output_path)]
        if inputs.lengths_path is not None:
            command.extend(["-l", str(inputs.lengths_path)])
        if inputs.batch_path is not None and inputs.groups_path is not None:  # ComBat-seq's condition
            command.extend(["-g", str(inputs.groups_path)])
            if inputs.group_column:
                command.extend(["--group-column", inputs.group_column])
    if inputs.batch_path is not None:  # 2026-12-06: ComBat-seq on the raw counts before the method
        command.extend(["-b", str(inputs.batch_path)])
        if inputs.batch_column:
            command.extend(["--batch-column", inputs.batch_column])
    if log_transform in LOG_TRANSFORMS:
        command.extend(["--log-transform", log_transform])
    result = _run_command(
        command,
        output_file=str(output_path),
        additional_output_files=[str(normalization_record_path(output_path))],
    )
    _note_log_choice(normalization_record_path(output_path), log_choice)
    return report + "\n\n" + result


def _note_log_choice(record_path, log_choice: str) -> None:
    """The record keeps why the log step was or was not taken (asked, auto, declined), so a later plan on the matrix
    knows whether to suggest it (2026-12-06)."""
    import json

    if log_choice not in ("asked", "auto", "declined") or not record_path.is_file():
        return
    try:
        record = json.loads(record_path.read_text())
    except (OSError, ValueError):
        return
    record_path.write_text(json.dumps({**record, "log_choice": log_choice}, indent=2) + "\n")
