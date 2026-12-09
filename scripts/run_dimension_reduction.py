#!/usr/bin/env python3
"""Run PCA, t-SNE or UMAP on a numeric table and record it (2026-11-30).

Reads the table with the same contract as the agent's input check (`dimred_core`, numpy and pandas only), and
writes three files: the coordinates (one row per point: id, optional group, one column per component), a scatter plot
of the first two components (coloured by group when a groups file is given) and ``<output>.dimred.json`` with every
setting used, what was dropped and, for PCA, the variance each component explains. With --metadata and --color-by
(2026-12-06) it also writes one plot per column, ``<output stem>.color-<column>.png``: a discrete column with one colour
per category and a legend, a continuous one as z-scores with a colour bar; points with no value are drawn grey.

PCA is scikit-learn's (features centred; scaled to unit variance only with --scale). t-SNE is scikit-learn's
(init="pca"); UMAP is umap-learn's. Both read the first 50 principal components when the table has more features.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from dimred_core import (  # noqa: E402
    NO_VALUE,
    NOT_IN_TABLE,
    color_columns,
    color_plot_path,
    METHOD_LABELS,
    METHODS,
    OBSERVATION_AXES,
    PRE_PCA_COMPONENTS,
    default_neighbors,
    default_perplexity,
    input_report,
    plot_path,
    record_path,
)


def _groups(groups_file: str, ids: list[str]) -> list[str] | None:
    """Each point's group from a two-column table (point id, group; a header row is fine)."""
    if not groups_file:
        return None
    frame = pd.read_csv(groups_file, sep=None, engine="python", header=None, dtype=str)
    lookup = dict(zip(frame.iloc[:, 0].str.strip(), frame.iloc[:, 1].str.strip()))
    found = [lookup.get(point) for point in ids]
    if not any(found):
        raise ValueError(f"no point id of the table is in the groups file {groups_file}")
    return [group or "unassigned" for group in found]


GREY = "#b0b0b0"


def _color_plot(plt, x, y, column, point_ids, names, title, path) -> None:
    """One scatter plot coloured by one metadata column; points without a value grey, underneath, in the legend."""
    figure, axes = plt.subplots(figsize=(7.2, 5))
    absent = np.array([point in set(column.absent) for point in point_ids])
    no_value = np.array([point in set(column.no_value) for point in point_ids])
    handles = []
    for mask, label, marker in ((absent, NOT_IN_TABLE, "x"), (no_value, NO_VALUE, "o")):
        if mask.any():
            handles.append(axes.scatter(x[mask], y[mask], s=22, c=GREY, marker=marker, linewidths=1,
                                        label=f"{label} ({int(mask.sum())})", zorder=1))
    if column.kind == "continuous":
        has = np.isfinite(column.z)
        limit = float(np.nanmax(np.abs(column.z))) or 1.0
        drawn = axes.scatter(x[has], y[has], s=28, c=column.z[has], cmap="RdBu_r", vmin=-limit, vmax=limit,
                             edgecolors="#404040", linewidths=0.3, zorder=2)
        bar = figure.colorbar(drawn, ax=axes)
        bar.set_label(f"{column.name} (z-score)")
        if handles:
            axes.legend(handles=handles, fontsize=8, frameon=False, loc="best")
    else:
        palette = plt.get_cmap("tab10" if len(column.categories) <= 10 else "tab20")
        for index, (category, count) in enumerate(column.categories.items()):
            mask = np.array([value == category for value in column.values])
            handles.append(axes.scatter(x[mask], y[mask], s=28, color=palette(index % palette.N),
                                        label=f"{category} ({count})", zorder=2))
        handles = handles[-len(column.categories):] + handles[:-len(column.categories)]  # categories first
        axes.legend(handles=handles, title=column.name, fontsize=8, title_fontsize=9, frameon=False,
                    loc="upper left", bbox_to_anchor=(1.01, 1.0))
    axes.set_xlabel(names[0])
    axes.set_ylabel(names[1])
    axes.set_title(f"{title}\ncoloured by {column.name} ({column.kind})", fontsize=10)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _color_record(column, path) -> dict:
    record = {"column": column.name, "type": column.kind, "type_source": column.kind_source, "why": column.why,
              "plot_file": str(path), "points_not_in_metadata": column.absent, "points_without_value": column.no_value}
    if column.kind == "continuous":
        record.update({"scale": "z-score: (value - mean) / SD (ddof 1) over the points with a value",
                       "mean": column.mean, "sd": column.sd})
    else:
        record["categories"] = {str(key): int(count) for key, count in column.categories.items()}
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description="PCA, t-SNE or UMAP on a numeric table.")
    parser.add_argument("-i", "--table", required=True)
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("-m", "--method", required=True, choices=METHODS)
    parser.add_argument("--observations", default="auto", choices=OBSERVATION_AXES)
    parser.add_argument("-k", "--n-components", type=int, default=2)
    parser.add_argument("--perplexity", type=float, default=None)
    parser.add_argument("--n-neighbors", type=int, default=None)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--scale", action="store_true", help="scale each feature to unit variance (PCA)")
    parser.add_argument("-g", "--groups", default="")
    parser.add_argument("--metadata", default="", help="a table with a sample-id column and columns to colour by")
    parser.add_argument("--color-by", action="append", default=[], help="a metadata column (repeat for several)")
    parser.add_argument("--color-type", default="auto",
                        help="auto, discrete, continuous, or column=type pairs separated by commas")
    args = parser.parse_args()
    color_by = [item for value in args.color_by for item in value.split(",") if item.strip()]

    report, ok, table = input_report(args.table, args.output, args.method, args.observations, args.n_components,
                                     args.perplexity, args.n_neighbors, args.groups, args.metadata, color_by,
                                     args.color_type)
    print(report)
    if not ok:
        return 2
    from sklearn.decomposition import PCA

    values = table.values - table.values.mean(axis=0)
    if args.scale:
        values = values / values.std(axis=0)
    points, features = values.shape
    settings: dict = {"method": args.method, "n_components": args.n_components, "seed": args.seed,
                      "observations": table.observations, "scaled": bool(args.scale)}
    explained = None
    if args.method == "pca":
        model = PCA(n_components=args.n_components, random_state=args.seed)
        coords = model.fit_transform(values)
        explained = [float(ratio) for ratio in model.explained_variance_ratio_]
        labels = [f"PC{index}" for index in range(1, args.n_components + 1)]
    else:
        reduced = values
        if features > PRE_PCA_COMPONENTS and points > PRE_PCA_COMPONENTS:
            reduced = PCA(n_components=PRE_PCA_COMPONENTS, random_state=args.seed).fit_transform(values)
            settings["pre_pca_components"] = PRE_PCA_COMPONENTS
        if args.method == "tsne":
            from sklearn.manifold import TSNE

            perplexity = args.perplexity or default_perplexity(points)
            settings["perplexity"] = perplexity
            coords = TSNE(n_components=args.n_components, perplexity=perplexity, init="pca",
                          random_state=args.seed).fit_transform(reduced)
            labels = [f"tSNE{index}" for index in range(1, args.n_components + 1)]
        else:
            import umap

            neighbors = args.n_neighbors or default_neighbors(points)
            settings["n_neighbors"] = neighbors
            coords = umap.UMAP(n_components=args.n_components, n_neighbors=neighbors,
                               random_state=args.seed).fit_transform(reduced)
            labels = [f"UMAP{index}" for index in range(1, args.n_components + 1)]
    groups = _groups(args.groups, table.point_ids)
    colored, _, _ = color_columns(args.metadata, table.point_ids, color_by, args.color_type)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(coords, columns=labels)
    frame.insert(0, "point", table.point_ids)
    if groups:
        frame.insert(1, "group", groups)
    for column in colored:
        name = column.name if column.name not in frame.columns else f"color:{column.name}"
        frame[name] = column.values
        if column.z is not None:
            frame[f"{name}_zscore"] = column.z
    frame.to_csv(output, sep="\t", index=False)

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axes = plt.subplots(figsize=(6, 5))
    y = coords[:, 1] if coords.shape[1] > 1 else np.zeros(points)
    if groups:
        for group in dict.fromkeys(groups):
            mask = np.array([item == group for item in groups])
            axes.scatter(coords[mask, 0], y[mask], s=24, label=group)
        axes.legend(fontsize=8, frameon=False)
    else:
        axes.scatter(coords[:, 0], y, s=24)
    names = labels[:2] if len(labels) > 1 else [labels[0], ""]
    if explained:
        names = [f"{name} ({ratio:.1%})" for name, ratio in zip(names, explained)] + names[len(explained):]
    axes.set_xlabel(names[0])
    axes.set_ylabel(names[1])
    title = f"{METHOD_LABELS[args.method]} of {Path(args.table).name} ({points} points)"
    axes.set_title(title)
    figure.tight_layout()
    figure.savefig(plot_path(output), dpi=150)
    plt.close(figure)
    for column in colored:
        _color_plot(plt, coords[:, 0], y, column, table.point_ids, names, title, color_plot_path(output, column.name))

    record = {
        "table_file": args.table, "table_sha256": hashlib.sha256(Path(args.table).read_bytes()).hexdigest(),
        "output_file": str(output), "plot_file": str(plot_path(output)), "points": points,
        "features_used": features, "features_read": table.features_read,
        "dropped_missing": table.dropped_missing, "dropped_constant": table.dropped_constant,
        "groups_file": args.groups or None, "metadata_file": args.metadata or None,
        "color_by": [_color_record(column, color_plot_path(output, column.name)) for column in colored],
        "settings": settings, "explained_variance_ratio": explained,
    }
    record_path(output).write_text(json.dumps(record, indent=2), encoding="utf-8")
    plots = [str(color_plot_path(output, column.name)) for column in colored]
    print(f"Wrote {output}, {plot_path(output)}" + "".join(f", {path}" for path in plots) + f" and {record_path(output)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
