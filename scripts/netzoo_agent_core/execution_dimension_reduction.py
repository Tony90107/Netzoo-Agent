"""Allow-listed PCA / t-SNE / UMAP adapter (2026-11-30): checks the table here, runs the method in its own process
(``run-dimred``: the image's separate scikit-learn and umap-learn environment)."""

from __future__ import annotations

from .command import _run_command
from .contracts import tool
from .data.dimension_reduction import METHOD_LABELS, color_plot_paths, input_report, plot_path, record_path

__all__ = ["reduce_dimensions"]


@tool
def reduce_dimensions(
    table_file: str,
    output_file: str,
    groups_file: str = "",
    reduction_method: str = "pca",
    observations: str = "auto",
    n_components: int = 2,
    perplexity: float = 0,
    n_neighbors: int = 0,
    seed: int = 0,
    scale_data: bool = False,
    metadata_file: str = "",
    color_by: str = "",
    color_type: str = "auto",
) -> str:
    """PCA, t-SNE or UMAP of a numeric table: coordinates TSV, scatter plot PNG and a JSON record."""
    report, ok, _ = input_report(table_file, output_file, reduction_method, observations, int(n_components),
                                 perplexity or None, n_neighbors or None, groups_file, metadata_file, color_by,
                                 color_type or "auto")
    if not ok:
        label = METHOD_LABELS.get(reduction_method, "Dimension reduction")
        return f"{label} input validation failed; no command was executed.\n\n" + report
    command = ["run-dimred", "-i", table_file, "-o", output_file, "-m", reduction_method,
               "--observations", observations, "-k", str(int(n_components)), "--seed", str(int(seed))]
    if perplexity:
        command += ["--perplexity", str(perplexity)]
    if n_neighbors:
        command += ["--n-neighbors", str(int(n_neighbors))]
    if scale_data:
        command.append("--scale")
    if groups_file:
        command += ["-g", groups_file]
    if color_by:
        command += ["--metadata", metadata_file, "--color-by", color_by,
                    "--color-type", color_type or "auto"]
    return report + "\n\n" + _run_command(
        command, output_file=output_file,
        additional_output_files=[str(plot_path(output_file)), *color_plot_paths(output_file, color_by),
                                 str(record_path(output_file))],
    )
