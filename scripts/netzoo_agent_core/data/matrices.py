"""Expression matrices found by what a folder's files hold, whatever they are called (2026-11-28).

For a plan whose priors SPONGE builds, or one that starts with SNAIL, the user's folder holds only the matrix: there is
no motif or PPI file to validate it against, so the complete-set discovery (`bundles`) cannot find it. Here a file is
a matrix when its first lines are a gene-by-sample table (`bundles._shape_roles`) and the planner's expression check
accepts it; the plan's own conditions (raw counts for SNAIL, LIONESS's minimum sample count) are checked on it too.
A folder with more than one such file is a choice for the user, never a pick.

With no prior to check gene IDs against, two shapes are refused by content: a matrix of only 0 and 1 (a mutation or
presence table; live 2026-11-28, data/blind-neutral/case-8/mut.ucec.csv was offered as expression) and a bulk matrix
with more columns than rows (samples down the rows, genes across: the same file read as 19754 samples).
"""

from __future__ import annotations

from pathlib import Path

_SUFFIXES = {".tsv", ".tab", ".txt", ".csv"}
_MAX_FILES = 40


def _binary(path: Path) -> bool:
    try:
        import pandas as pd

        frame = pd.read_csv(path, sep=None, engine="python", index_col=0, nrows=2000)
        values = frame.apply(pd.to_numeric, errors="coerce").stack().dropna()
    except Exception:  # noqa: BLE001
        return False
    return not values.empty and bool(values.isin([0, 1]).all())


def folder_matrices(folder: Path, *, raw_counts: bool = False, min_samples: int = 0) -> list[Path]:
    """The expression matrices in `folder` (not its subfolders) that meet the conditions."""
    from .bundles import _shape_roles
    from .inspection import expression_sample_count
    from .normalization import raw_count_signal
    from .tables import _read_checked_table, _validate_expression

    if not folder.is_dir():
        return []
    files = sorted(path for path in folder.iterdir()
                   if path.is_file() and not path.is_symlink() and path.suffix.casefold() in _SUFFIXES
                   and not path.name.endswith(".normalization.json"))
    if len(files) > _MAX_FILES:
        return []
    found = []
    for path in files:
        if "expression_file" not in _shape_roles(path):
            continue
        try:
            check = _validate_expression(_read_checked_table("Expression", str(path)))
        except Exception:  # noqa: BLE001 - an unreadable table is not a matrix
            continue
        if not check.ok or _binary(path):
            continue
        if check.data_rows is not None and check.data_columns is not None and check.data_rows <= check.data_columns:
            continue
        if raw_counts and raw_count_signal(str(path)) is None:
            continue
        if min_samples and expression_sample_count(str(path))[0] < min_samples:
            continue
        found.append(path)
    return found
