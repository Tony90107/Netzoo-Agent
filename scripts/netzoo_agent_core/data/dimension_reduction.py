"""PCA, t-SNE and UMAP input contract for the agent (2026-11-30): `dimred_core` with the agent's path resolution.

The contract itself lives in ``scripts/dimred_core.py`` (numpy and pandas only), which the runner imports in the image's
separate scikit-learn and umap-learn environment, where this package cannot be imported.
"""

from __future__ import annotations

from dimred_core import (  # noqa: F401 - re-exported
    COLOR_TYPES,
    METHOD_LABELS,
    METHODS,
    MIN_POINTS,
    OBSERVATION_AXES,
    ReductionTable,
    color_plot_path,
    default_neighbors,
    default_perplexity,
    parse_color_type,
    plot_path,
    record_path,
    split_color_by,
)
from dimred_core import input_report as _input_report
from dimred_core import load_table as _load_table

from .paths import _resolve_user_path


def load_table(table_file: str, observations: str = "auto") -> ReductionTable:
    return _load_table(str(_resolve_user_path(table_file)), observations)


def input_report(table_file: str, output_file: str, method: str, observations: str = "auto", n_components: int = 2,
                 perplexity: float | None = None, n_neighbors: int | None = None, groups_file: str = "",
                 metadata_file: str = "", color_by="", color_type="auto"):
    report, ok, table = _input_report(str(_resolve_user_path(table_file)), output_file, method, observations,
                                      n_components, perplexity, n_neighbors,
                                      str(_resolve_user_path(groups_file)) if groups_file else "",
                                      str(_resolve_user_path(metadata_file)) if metadata_file else "",
                                      color_by, color_type or "auto")
    report = report.replace(str(_resolve_user_path(table_file)), table_file)
    if metadata_file:
        report = report.replace(str(_resolve_user_path(metadata_file)), metadata_file)
    return report, ok, table


def color_plot_paths(output_file: str, color_by) -> list[str]:
    """The plot each colour-by column gets."""
    return [str(color_plot_path(output_file, column)) for column in split_color_by(color_by)]
