"""Content checks for the six packages' outputs (architecture repair phase 6, 2026-12-01).

Before, outputs were checked for shape only: a LIONESS .npy with NaN or Inf passed, SCORPION's network table was read
for its header alone, and no output's TF and gene identifiers were compared with the inputs. These checks read the
values: every number is finite, a network is not one constant value, and the identifiers an output names are ones its
inputs had. Large tables are read in chunks. Each check returns error lines (empty when it passes) and never raises.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

__all__ = ["check_identifiers", "check_npy", "check_numeric_frame", "check_table_values", "table_ids"]

_CHUNK = 200_000


def check_numeric_frame(values: pd.DataFrame | np.ndarray, label: str, *, constant_ok: bool = False) -> list[str]:
    """Every value is a finite number, and (unless `constant_ok`) not all values are the same."""
    array = np.asarray(values, dtype=float)
    if array.size == 0:
        return [f"{label} has no values"]
    if not np.isfinite(array).all():
        bad = int((~np.isfinite(array)).sum())
        return [f"{label} has {bad} value(s) that are NaN or infinite"]
    if not constant_ok and array.size > 1 and float(np.nanmax(array)) == float(np.nanmin(array)):
        return [f"{label} holds one constant value ({float(array.flat[0])}) everywhere"]
    return []


def check_table_values(path: Path, label: str, *, first_value_column: int, header: bool,
                       constant_ok: bool = False) -> list[str]:
    """`check_numeric_frame` over a large tab-separated table, chunk by chunk, from `first_value_column` on."""
    low, high, rows, count = np.inf, -np.inf, 0, 0
    try:
        for chunk in pd.read_csv(path, sep="\t", header=0 if header else None, chunksize=_CHUNK, low_memory=False):
            values = chunk.iloc[:, first_value_column:].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
            if values.size == 0:
                continue
            if not np.isfinite(values).all():
                return [f"{label} has values that are NaN, infinite or not numbers"]
            low, high, rows = min(low, values.min()), max(high, values.max()), rows + len(chunk)
            count += values.size
    except (OSError, ValueError) as error:
        return [f"{label} could not be read for its values: {error}"]
    if rows == 0:
        return [f"{label} has no values"]
    if not constant_ok and count > 1 and low == high:
        return [f"{label} holds one constant value ({low}) everywhere"]
    return []


def check_npy(path: Path, label: str) -> list[str]:
    """A NumPy output, memory-mapped and checked slice by slice."""
    try:
        array = np.load(path, mmap_mode="r", allow_pickle=False)
    except (OSError, ValueError) as error:
        return [f"{label} could not be loaded: {error}"]
    flat = array.reshape(-1)
    low, high = np.inf, -np.inf
    for start in range(0, flat.size, _CHUNK * 10):
        block = np.asarray(flat[start:start + _CHUNK * 10], dtype=float)
        if not np.isfinite(block).all():
            return [f"{label} has values that are NaN or infinite"]
        low, high = min(low, block.min()), max(high, block.max())
    if flat.size > 1 and low == high:
        return [f"{label} holds one constant value ({low}) everywhere"]
    return []


def table_ids(path: str | None, column: int = 0, *, header: bool | None = None) -> set[str] | None:
    """The identifiers in one column of an input table, or None when it cannot be read (then nothing is compared)."""
    if not path:
        return None
    from .paths import _resolve_user_path

    try:
        resolved = _resolve_user_path(path)
        with resolved.open("r", encoding="utf-8", errors="replace") as handle:
            first = handle.readline().rstrip("\n")
        sep = "\t" if "\t" in first else "," if "," in first else r"\s+"
        cells = [cell for cell in __import__("re").split(sep, first.strip()) if cell != ""]
        if column >= len(cells):
            return None
        frame = pd.read_csv(resolved, sep=sep, header=None, usecols=[column], dtype=str,
                            engine="c" if sep != r"\s+" else "python")
    except (OSError, ValueError, IndexError):
        return None
    if header is None:  # a first row whose last cell is not a number is a header (sample names, "force")
        header = len(cells) > 1 and pd.isna(pd.to_numeric(cells[-1], errors="coerce"))
    ids = {value.strip() for value in frame.iloc[1 if header else 0:, 0].dropna().astype(str)}
    return ids or None


def check_identifiers(found: set[str], allowed: set[str] | None, label: str, what: str) -> list[str]:
    """The identifiers an output names are among its inputs' (a header word such as "gene" is allowed)."""
    if allowed is None or not found:
        return []
    unknown = sorted(found - allowed - {"tf", "gene", "target", "source", "regulator", "TF", "Gene"})
    if unknown:
        shown = ", ".join(unknown[:5])
        return [f"{label} names {len(unknown)} {what} that no input has (for example {shown})"]
    return []
