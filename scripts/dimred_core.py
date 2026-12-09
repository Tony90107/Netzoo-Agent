"""Input contract (standalone: numpy and pandas only, so the image's scikit-learn environment can import it
without the agent package) for PCA, t-SNE and UMAP on any numeric table (2026-11-30, user: the agent should run these three on
any table input, e.g. an expression matrix, LIONESS networks or PORCUPINE scores).

The table is read as it is: leading text columns (gene names, a TF and a gene column) label the rows, the numeric
columns are the values. The points of the plot are the samples. Which axis holds them is a setting (`observations`):
"columns" (genes or edges by samples, as every NetZoo matrix), "rows" (samples by features), or "auto", which takes
the shorter axis -- omics tables have far more features than samples -- and says which one it took. Features that
are missing in some point or constant across points are dropped and counted, never imputed.

The points can be coloured by columns of a metadata table (2026-12-06, `color_columns`): one plot per column. A discrete
column (text, or a few repeated whole numbers) gets one colour per category and a legend; a continuous one is z-scored
over the points and drawn on a colour scale with a colour bar. The type is detected unless the request states it.
Points the metadata table lacks, or that have no value, are counted, named and drawn grey.
"""

from __future__ import annotations

import math
import re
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
                 groups_file: str = "", metadata_file: str = "", color_by="", color_type="auto"
                 ) -> tuple[str, bool, ReductionTable | None]:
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
    _, color_lines, color_problems = color_columns(metadata_file, table.point_ids, color_by, color_type)
    lines += color_lines
    problems += color_problems
    lines += [f"- error: {problem}." for problem in problems]
    return "\n".join(lines), not problems, (table if not problems else None)


# --- colour the points by a metadata column (2026-12-06, user: "tSNE、PCA、Umap 選不同欄位標記（Discrete、Continuous ->
# z score）") ------------------------------------------------------------------------------------------------------------

COLOR_TYPES = ("auto", "discrete", "continuous")
DISCRETE_MAX_LEVELS = 10
"""A numeric column is read as discrete (one colour per value) when its values are whole numbers with at most this many
distinct values and at least one value repeated (stage 1-4, 0/1 flags); any other numeric column is continuous."""
NOT_IN_TABLE = "not in metadata table"
NO_VALUE = "missing value"


@dataclass
class ColorColumn:
    name: str
    kind: str                      # "discrete" or "continuous"
    kind_source: str               # "auto" or "requested"
    why: str                       # why this type, in words
    values: list                   # per point: the category (str) or the number (float); None when there is none
    absent: list[str]              # points not in the metadata table
    no_value: list[str]            # points in the table whose value is empty
    z: np.ndarray | None = None    # continuous: the z-scores (NaN where there is no value)
    mean: float | None = None
    sd: float | None = None
    categories: dict | None = None  # discrete: category -> count, in first-seen order


def split_color_by(color_by) -> list[str]:
    """The columns to colour by, from a list or a comma-separated text ("stage, age")."""
    items = color_by if isinstance(color_by, (list, tuple)) else str(color_by or "").split(",")
    return list(dict.fromkeys(item.strip() for item in items if str(item).strip()))


def parse_color_type(color_type, columns: list[str]) -> tuple[dict[str, str], list[str]]:
    """({column: auto|discrete|continuous}, problems) from "auto", "discrete", "continuous" (every column) or
    "stage=discrete, age=continuous" (per column; columns left out are auto)."""
    text = str(color_type or "auto").strip()
    kinds = {column: "auto" for column in columns}
    problems: list[str] = []
    if text.casefold() in COLOR_TYPES:
        return {column: text.casefold() for column in columns}, problems
    for item in text.split(","):
        if not item.strip():
            continue
        column, _, kind = item.rpartition("=")
        column, kind = column.strip(), kind.strip().casefold()
        if kind not in COLOR_TYPES or not column:
            problems.append(f"color_type must be auto, discrete, continuous or column=type; got {item.strip()!r}")
        elif column not in kinds:
            problems.append(f"color_type names {column!r}, which is not a colour-by column ({', '.join(columns)})")
        else:
            kinds[column] = kind
    return kinds, problems


def color_plot_path(output_file: str | Path, column: str) -> Path:
    """The scatter plot coloured by one column: <output stem>.color-<column>.png next to the plain plot."""
    base = plot_path(output_file)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", column).strip("_.") or "column"
    return base.with_name(f"{base.stem}.color-{safe}.png")


def _read_metadata(path: Path) -> pd.DataFrame:
    sep = "," if path.suffix.casefold() == ".csv" else "\t"
    frame = pd.read_csv(path, sep=sep, header=0, dtype=str)
    if frame.shape[1] == 1:  # another delimiter
        frame = pd.read_csv(path, sep=None, engine="python", header=0, dtype=str)
    frame.columns = [str(column).strip() for column in frame.columns]
    return frame.apply(lambda column: column.str.strip()).replace("", np.nan)


def _id_column(frame: pd.DataFrame, point_ids: list[str]) -> tuple[pd.DataFrame, str, int]:
    """(metadata as rows = samples, the id column's name, matches): the column whose values match the most point ids;
    a table with the samples as its columns (attributes as rows) is turned around first."""
    wanted = set(point_ids)
    best, matches = frame.columns[0], -1
    for column in frame.columns:
        found = len(wanted & set(frame[column].dropna()))
        if found > matches:
            best, matches = column, found
    across = len(wanted & set(frame.columns[1:]))
    if across > matches:  # samples are the columns: the first column names the attributes
        turned = frame.set_index(frame.columns[0]).T.reset_index()
        turned.columns = ["sample", *[str(name).strip() for name in turned.columns[1:]]]
        return turned, "sample", across
    return frame, str(best), matches


def _detect_kind(values: pd.Series) -> tuple[str, str]:
    present = values.dropna()
    numbers = pd.to_numeric(present, errors="coerce")
    if numbers.isna().any():
        example = present[numbers.isna()].iloc[0]
        return "discrete", f"auto: it has text values (e.g. {example!r})"
    levels = numbers.nunique()
    if levels <= 1:
        return "discrete", "auto: it has a single value"
    whole = bool(np.all(np.isclose(numbers, np.round(numbers))))
    if whole and levels <= DISCRETE_MAX_LEVELS and levels < len(numbers):
        return "discrete", f"auto: whole numbers with {levels} distinct values, some repeated"
    return "continuous", (f"auto: numbers with {levels} distinct values" if whole else "auto: numbers with decimals")


def color_columns(metadata_file: str, point_ids: list[str], color_by, color_type="auto"
                  ) -> tuple[list[ColorColumn], list[str], list[str]]:
    """(columns, report lines, problems): each colour-by column read for the points, typed (detected or as asked),
    continuous ones z-scored over the points that have a value. Points not in the table or without a value are kept
    and listed (the plot draws them grey), never dropped silently."""
    columns = split_color_by(color_by)
    if not columns:
        return [], [], []
    if not metadata_file:
        return [], [], [f"colouring by {', '.join(columns)} needs a metadata table (metadata_file) with a sample-id "
                        "column and those columns"]
    path = Path(metadata_file)
    if not path.is_file():
        return [], [], [f"metadata file not found: {metadata_file}"]
    kinds, problems = parse_color_type(color_type, columns)
    try:
        frame = _read_metadata(path)
    except Exception as error:  # noqa: BLE001 - the reason is the report
        return [], [], [f"{path.name} could not be read as a table: {error}"]
    frame, id_column, matches = _id_column(frame, point_ids)
    if matches <= 0:
        return [], [], [f"no point id of the table (e.g. {', '.join(point_ids[:3])}) is in any column of {path.name}"]
    frame = frame.dropna(subset=[id_column])
    duplicated = int(frame[id_column].duplicated().sum())
    frame = frame.drop_duplicates(subset=[id_column]).set_index(id_column)
    absent = [point for point in point_ids if point not in frame.index]
    extra = len(set(frame.index) - set(point_ids))
    lines = [f"- metadata: {metadata_file}; sample ids in column {id_column!r}: {len(point_ids) - len(absent)} of "
             f"{len(point_ids)} points found"
             + (f"; {_count(extra, 'metadata row')} {'names' if extra == 1 else 'name'} no point of the table (not used)" if extra else "")
             + (f"; {_count(duplicated, 'repeated id')} (the first row is used)" if duplicated else "")]
    if absent:
        lines.append(f"- not in the metadata table: {_count(absent, 'point')} ({_some(absent)}); drawn grey as "
                     f"'{NOT_IN_TABLE}'")
    available = [column for column in frame.columns]
    out: list[ColorColumn] = []
    for name in columns:
        if name not in frame.columns:
            problems.append(f"column {name!r} is not in {path.name}; its columns are {', '.join(available)}")
            continue
        series = frame[name].reindex(point_ids)
        no_value = [point for point, value in zip(point_ids, series) if point not in absent and pd.isna(value)]
        if series.dropna().empty:
            problems.append(f"column {name!r} has no value for any point of the table")
            continue
        detected, why = _detect_kind(series)
        kind = detected if kinds[name] == "auto" else kinds[name]
        source = "auto" if kinds[name] == "auto" else "requested"
        if source == "requested":
            why = "as requested" + ("" if kind == detected else f" (detected: {detected})")
        missing_note = (f"; {_count(no_value, 'point')} with no value ({_some(no_value)}), drawn grey as '{NO_VALUE}'"
                        if no_value else "")
        if kind == "continuous":
            numbers = pd.to_numeric(series, errors="coerce")
            bad = series.notna() & numbers.isna()
            if bad.any():
                problems.append(f"column {name!r} cannot be continuous: it has text values "
                                f"(e.g. {series[bad].iloc[0]!r})")
                continue
            present = numbers.dropna()
            sd = float(present.std(ddof=1)) if len(present) > 1 else 0.0
            if not sd > 0:
                problems.append(f"column {name!r} cannot be z-scored: its values do not vary across the points")
                continue
            mean = float(present.mean())
            z = ((numbers - mean) / sd).to_numpy(dtype=float)
            out.append(ColorColumn(name, kind, source, why, [None if pd.isna(v) else float(v) for v in numbers],
                                   absent, no_value, z=z, mean=mean, sd=sd))
            lines.append(f"- colour by {name}: continuous ({why}), drawn as a z-score ((value - {mean:.4g}) / SD "
                         f"{sd:.4g}, over the {len(present)} points with a value) with a colour bar" + missing_note)
        else:
            labels = [None if pd.isna(v) else _category(v) for v in series]
            counts = pd.Series([v for v in labels if v is not None]).value_counts()
            categories = {key: int(counts[key]) for key in _ordered(counts.index)}
            out.append(ColorColumn(name, kind, source, why, labels, absent, no_value, categories=categories))
            shown = ", ".join(f"{key} ({count})" for key, count in list(categories.items())[:12])
            more = f", and {len(categories) - 12} more" if len(categories) > 12 else ""
            lines.append(f"- colour by {name}: discrete ({why}), one colour per category with a legend -- "
                         f"{len(categories)} categories: {shown}{more}" + missing_note)
            if len(categories) > 20:
                lines.append(f"- note: {name} has {len(categories)} categories; colours repeat after 20, so some are "
                             "hard to tell apart")
    return out, lines, problems


def _category(value) -> str:
    """'1.0' and '1' are the same category."""
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.notna(number) and float(number).is_integer():
        return str(int(number))
    return str(value)


def _ordered(categories) -> list[str]:
    """Numbers in numeric order, text in alphabetical order (numbers first)."""
    def key(value: str):
        number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
        return (0, float(number), "") if pd.notna(number) else (1, 0.0, value.casefold())
    return sorted(categories, key=key)


def _count(items, noun: str) -> str:
    number = items if isinstance(items, int) else len(items)
    return f"{number} {noun}" + ("" if number == 1 else "s")


def _some(points: list[str], limit: int = 5) -> str:
    return ", ".join(points[:limit]) + (f", and {len(points) - limit} more" if len(points) > limit else "")
