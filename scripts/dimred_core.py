"""Input contract (standalone: numpy and pandas only, so the image's scikit-learn environment can import it
without the agent package) for PCA, t-SNE and UMAP on any numeric table (2026-11-30, user: the agent should run these three on
any table input, e.g. an expression matrix, LIONESS networks or PORCUPINE scores).

The table is read as it is: leading text columns (gene names, a TF and a gene column) label the rows, the numeric
columns are the values. The points of the plot are the samples. Which axis holds them is a setting (`observations`):
"columns" (genes or edges by samples, as every NetZoo matrix), "rows" (samples by features), or "auto", which takes
the shorter axis -- omics tables have far more features than samples -- and says which one it took. Features that
are missing in some point or constant across points are dropped and counted, never imputed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

METHODS = ("pca", "tsne", "umap")
METHOD_LABELS = {"pca": "PCA", "tsne": "t-SNE", "umap": "UMAP"}
OBSERVATION_AXES = ("auto", "columns", "rows")
MIN_POINTS = {"pca": 3, "tsne": 5, "umap": 5}
"""The fewest points each method runs on: PCA needs three for a second component worth reading; t-SNE's perplexity
and UMAP's neighbourhood need at least four other points."""
PRE_PCA_COMPONENTS = 50
"""t-SNE and UMAP read the first 50 principal components when the table has more features (the usual practice for
omics tables: it removes noise and makes them fast); fewer features are read as they are."""


@dataclass
class ReductionTable:
    values: np.ndarray          # points x features
    point_ids: list[str]
    observations: str           # "columns" or "rows": the axis the points were on in the file
    features_read: int
    dropped_missing: int
    dropped_constant: int
    text_columns: list[str]


def record_path(output_file: str | Path) -> Path:
    path = Path(output_file)
    return path.with_name(path.name + ".dimred.json")


def plot_path(output_file: str | Path) -> Path:
    path = Path(output_file)
    return path.with_suffix(".png") if path.suffix else path.with_name(path.name + ".png")


def _read(path: Path) -> pd.DataFrame:
    sep = "," if path.suffix.casefold() == ".csv" else None
    frame = pd.read_csv(path, sep=sep or "\t", header=0)
    if frame.shape[1] == 1 and sep is None:  # space separated (LIONESS text output) or another delimiter
        frame = pd.read_csv(path, sep=r"\s+", header=0, engine="python")
    return frame


def load_table(table_file: str, observations: str = "auto") -> ReductionTable:
    """The table as points x features. Raises ValueError with the reason when it cannot be used."""
    path = Path(table_file)
    if not path.is_file():
        raise ValueError(f"table file not found: {table_file}")
    frame = _read(path)
    numeric = frame.apply(pd.to_numeric, errors="coerce")
    is_number = [bool(numeric[column].notna().mean() >= 0.9) for column in frame.columns]
    text = [column for column, number in zip(frame.columns, is_number) if not number]
    values = numeric[[column for column, number in zip(frame.columns, is_number) if number]]
    if values.shape[1] < 2 or values.shape[0] < 2:
        raise ValueError(f"{path.name} has {values.shape[1]} numeric columns and {values.shape[0]} rows; a table "
                         "with at least two of each is needed")
    row_ids = (frame[text].astype(str).agg("|".join, axis=1).tolist() if text
               else [str(index) for index in range(1, len(frame) + 1)])
    axis = observations if observations in ("rows", "columns") else (
        "columns" if values.shape[1] <= values.shape[0] else "rows")
    if axis == "columns":
        matrix, point_ids = values.to_numpy(dtype=float).T, [str(column) for column in values.columns]
    else:
        matrix, point_ids = values.to_numpy(dtype=float), row_ids
    finite = np.isfinite(matrix).all(axis=0)
    dropped_missing = int((~finite).sum())
    matrix = matrix[:, finite]
    varying = matrix.std(axis=0) > 0 if matrix.size else np.zeros(0, dtype=bool)
    dropped_constant = int((~varying).sum())
    matrix = matrix[:, varying]
    if matrix.shape[1] < 2:
        raise ValueError(f"{path.name}: fewer than two features vary across the points after dropping missing "
                         f"({dropped_missing}) and constant ({dropped_constant}) ones")
    return ReductionTable(matrix, point_ids, axis, int(finite.size), dropped_missing, dropped_constant,
                          [str(column) for column in text])


def default_perplexity(points: int) -> float:
    """sklearn's default 30, lowered to (points - 1) / 3 for small tables (perplexity must stay below the points)."""
    return float(min(30.0, max(2.0, math.floor((points - 1) / 3))))


def default_neighbors(points: int) -> int:
    """UMAP's default 15, lowered to points - 1 for small tables."""
    return int(min(15, points - 1))


def input_report(table_file: str, output_file: str, method: str, observations: str = "auto",
                 n_components: int = 2, perplexity: float | None = None, n_neighbors: int | None = None,
                 groups_file: str = "") -> tuple[str, bool, ReductionTable | None]:
    """(report, ok, table): what the run will read, or why it cannot run. Nothing is written."""
    lines = [f"Dimension reduction input check ({METHOD_LABELS.get(method, method)})"]
    if method not in METHODS:
        return "\n".join(lines + [f"- error: method must be one of {', '.join(METHODS)}; got {method!r}."]), False, None
    if observations not in OBSERVATION_AXES:
        return "\n".join(lines + [f"- error: observations must be auto, columns or rows; got {observations!r}."]), \
            False, None
    if not output_file:
        return "\n".join(lines + ["- error: an output file is needed."]), False, None
    try:
        table = load_table(table_file, observations)
    except Exception as error:  # noqa: BLE001 - the reason is the report
        return "\n".join(lines + [f"- error: {error}"]), False, None
    points, features = table.values.shape
    lines += [f"- table: {table_file}",
              f"- points (samples): {points}, from the {table.observations}"
              + (" (auto: the shorter axis)" if observations == "auto" else ""),
              f"- features used: {features} of {table.features_read}"
              + (f"; dropped {table.dropped_missing} with missing values" if table.dropped_missing else "")
              + (f"; dropped {table.dropped_constant} constant" if table.dropped_constant else "")]
    if table.text_columns:
        lines.append(f"- label columns: {', '.join(table.text_columns)}")
    problems = []
    if points < MIN_POINTS[method]:
        problems.append(f"{METHOD_LABELS[method]} needs at least {MIN_POINTS[method]} points; the table has {points}")
    if not 1 <= int(n_components) <= max(1, min(points - 1, features)):
        problems.append(f"n_components must be between 1 and {max(1, min(points - 1, features))}; got {n_components}")
    if method == "tsne" and perplexity is not None and not 0 < float(perplexity) < points:
        problems.append(f"perplexity must be above 0 and below the {points} points; got {perplexity}")
    if method == "umap" and n_neighbors is not None and not 2 <= int(n_neighbors) < points:
        problems.append(f"n_neighbors must be at least 2 and below the {points} points; got {n_neighbors}")
    if groups_file and not Path(groups_file).is_file():
        problems.append(f"groups file not found: {groups_file}")
    lines += [f"- error: {problem}." for problem in problems]
    return "\n".join(lines), not problems, (table if not problems else None)
