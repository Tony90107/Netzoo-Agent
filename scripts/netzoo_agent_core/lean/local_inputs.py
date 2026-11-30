"""R15c (2026-11-27): before asking for input files, look at what is already in the workspace -- in code.

User, 2026-11-27: the agent asked "do you have a motif prior, a PPI prior, a GMT?" while data/ held a complete set
for the plan; it should find such a folder and ask whether to use it or take the user's own paths. Generic: nothing
here names a folder. Folders are found and checked by the planner's own content-validated discovery
(`data.bundles.discover_coherent_bundles`: the files of one folder that validate together, gene IDs included), the
shipped toy and fixture folders left out unless Synthetic test mode is on (AGENTS.md, 2026-11-12 user decision).

- A folder the request names that holds a validated set states the conditions its files answer (the motif and PPI
  priors, the matrix, its sample count and raw counts, the sample networks, a gene-set file): read from the files,
  not from words, so they are not asked again.
- Otherwise, when a folder in data/ answers every file condition the request left unstated, the question offers it:
  use it, or give your own paths. A bare "yes" to a question offering one folder is read as choosing it.

2026-11-28 (user: the same for all six packages): SCORPION plans are offered folders like PANDA's (single-cell matrix
with its priors). A plan whose priors SPONGE builds, or that is SNAIL alone, needs only the matrix from the user: a
folder holding exactly one matrix that meets the plan's conditions (`data.matrices`) is offered.
"""

from __future__ import annotations

import re
from pathlib import Path

FOUND_HEAD = "I found files in data/ that fit this plan:"
"""First line of the offer; `chosen_folder` reads the offered folders back from the question that carries it."""

FILE_CONDITIONS = frozenset({"motif", "ppi", "gmt", "expression", "raw", "count", "per_sample", "regulatory"})
_FIRST_ACTION = {"PANDA": "run_panda", "LIONESS-PANDA": "run_lioness_panda", "PORCUPINE": "run_porcupine",
                 "SCORPION": "run_scorpion"}
_PRIORS = frozenset({"motif", "ppi"})
_YES = frozenset({"yes", "y", "yeah", "yep", "ok", "okay", "sure", "correct", "是", "好", "對", "可以"})
_MAX_OFFERED = 3


def _action(steps: list[str]) -> str | None:
    """The first network step's planner action (preparation steps come first and take its files)."""
    return next((_FIRST_ACTION[step] for step in steps if step in _FIRST_ACTION), None)


def _folder_of(bundle) -> Path:
    from ..data.paths import _resolve_user_path

    return _resolve_user_path(next(iter(bundle.values.values()))).resolve().parent


def _gmt_in(folder: Path) -> Path | None:
    from ..data.discovery import best_named_file

    named = best_named_file(folder, ("pathway", "gmt", "signature"))
    if named is not None:
        return named
    files = sorted(path for path in folder.iterdir() if path.is_file() and path.suffix.casefold() == ".gmt")
    return files[0] if len(files) == 1 else None


def covered(bundle, steps: list[str]) -> dict[str, str]:
    """The conditions a validated folder answers from its files, each with the words that say how."""
    from ..data.inspection import expression_sample_count
    from ..data.normalization import raw_count_signal

    values, found = bundle.values, {}
    if cells := values.get("cell_expression_file"):
        found["expression"] = f"single-cell matrix {Path(cells).name}"
    if expression := values.get("expression_file"):
        name = Path(expression).name
        found["expression"] = f"expression matrix {name}"
        samples, _ = expression_sample_count(expression)
        if samples:
            found["count"] = f"{samples} samples in {name}"
        if raw_count_signal(expression) is not None:
            found["raw"] = f"{name} holds raw counts"
    for key, role, words in (("motif", "motif_file", "TF-motif prior"), ("ppi", "ppi_file", "PPI prior")):
        if values.get(role):
            found[key] = f"{words} {Path(values[role]).name}"
    if network := values.get("sample_network_file"):  # validated as labelled sample-specific TF-gene networks
        name = Path(network).name
        found.update(per_sample=f"sample networks {name}", regulatory=f"TF-to-gene networks {name}",
                     count=f"at least 8 sample networks in {name}")
    if "PORCUPINE" in steps:
        gmt = values.get("pathway_file") or _gmt_in(_folder_of(bundle))
        if gmt:
            found["gmt"] = f"gene sets {Path(gmt).name}"
    return found


def _bundles(action: str, root: Path) -> list:
    from .. import settings
    from ..data.bundles import discover_coherent_bundles
    from ..data.discovery import is_shipped_data

    found = discover_coherent_bundles(action, root, {}) if root.is_dir() else []
    return [bundle for bundle in found
            if settings.TEST_DATA_MODE or not any(is_shipped_data(value) for value in bundle.values.values())]


def _matrix_only(steps: list[str], file_gaps: list[str]) -> bool:
    """The user's folder needs to hold only the matrix: SPONGE builds the priors (no prior is asked), or the plan is
    SNAIL with no network step reading priors."""
    builders = {"PANDA", "LIONESS-PANDA", "SCORPION"}
    if _PRIORS & set(file_gaps):
        return False
    # SNAIL with a network step whose priors the user has keeps the complete-set offer (the priors come with it).
    return ("SPONGE-PRIORS" in steps and any(step in builders for step in steps)) or set(steps) == {
        "NORMALIZE-EXPRESSION"}


def _cells_labelled(table: Path) -> bool:
    """A sparse table is a cells matrix when a table beside it lists its columns as cells (a cell metadata table).
    With no prior to check gene IDs against, sparsity alone cannot tell genes x cells from samples x genes: a
    mutation-count table (data/blind-neutral/case-8/mut.ucec.csv, 97% zeros, counts up to 9) passed it (2026-11-28)."""
    import pandas as pd

    try:
        columns = set(pd.read_csv(table, sep=None, engine="python", nrows=0).columns[1:].astype(str))
    except Exception:  # noqa: BLE001
        return False
    for other in sorted(table.parent.iterdir()):
        if other == table or not other.is_file() or other.suffix.casefold() not in (".tsv", ".csv", ".txt", ".tab"):
            continue
        try:
            ids = set(pd.read_csv(other, sep=None, engine="python", usecols=[0]).iloc[:, 0].astype(str))
        except Exception:  # noqa: BLE001
            continue
        if columns and len(columns & ids) >= 0.5 * len(columns):
            return True
    return False


def _matrix_folders(root: Path, steps: list[str], *, inside: bool = False) -> list:
    """One bundle-like record per folder holding exactly one matrix the plan's first step can read (by content)."""
    from types import SimpleNamespace

    from .. import settings
    from ..data.bundles import _candidate_directories
    from ..data.discovery import is_shipped_data
    from ..data.inspection import LIONESS_MIN_SAMPLES
    from ..data.matrices import folder_matrices

    folders = [root] if inside else _candidate_directories("run_panda", root) if root.is_dir() else []
    role = "cell_expression_file" if "SCORPION" in steps else "expression_file"
    found = []
    for folder in folders:
        if not settings.TEST_DATA_MODE and is_shipped_data(str(folder / "x")):
            continue
        if role == "cell_expression_file":  # single cells: a 10x directory or a sparse table, any shape
            from ..data.bundles import _shape_roles, _ten_x_directory, looks_single_cell

            ten_x = _ten_x_directory(folder)
            matrices = [ten_x] if ten_x else [path for path in sorted(folder.iterdir()) if path.is_file()
                                              and role in _shape_roles(path) and looks_single_cell(path)
                                              and _cells_labelled(path)]
        else:
            matrices = folder_matrices(folder, raw_counts="NORMALIZE-EXPRESSION" in steps,
                                       min_samples=LIONESS_MIN_SAMPLES if "LIONESS-PANDA" in steps else 0)
        if len(matrices) == 1:
            found.append(SimpleNamespace(values={role: str(matrices[0])}))
    return found


def _summary(bundle, cover: dict[str, str]) -> str:
    from ..contracts import _display_path

    parts = []
    for role in ("expression_file", "cell_expression_file", "sample_network_file"):
        if value := bundle.values.get(role):
            kind = "count matrix" if "raw" in cover and role == "expression_file" else (
                "expression matrix" if role == "expression_file" else
                "single-cell matrix" if role == "cell_expression_file" else "sample networks")
            samples = re.match(r"(?:at least )?\d+", cover.get("count", ""))
            parts.append(f"{Path(value).name} ({kind}{f', {samples.group(0)} samples' if samples else ''})")
    parts += [cover[key] for key in ("motif", "ppi", "gmt") if key in cover]
    return f"- {_display_path(_folder_of(bundle))}: {', '.join(parts)}"


def matrix_scale(path: Path) -> dict | None:
    """What a gene-by-sample table's numbers say about its scale (2026-11-30): {"counts": bool, "words": ...}, or None
    when it cannot be read as a numeric matrix. Counts: no negative value, a largest value of at least 100, and whole
    numbers (99% of all values, or half of the non-zero ones as in RSEM expected counts) -- `raw_count_signal`'s test
    without its uneven-totals part, which decides a note, not whether the values are counts."""
    import numpy as np
    import pandas as pd

    from ..data.normalization import _EXPECTED_WHOLE_SHARE, _RAW_MIN_MAX, _RAW_WHOLE_SHARE

    try:
        frame = pd.read_csv(path, sep="," if path.suffix.casefold() == ".csv" else "\t", index_col=0)
        matrix = frame.apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    except Exception:  # noqa: BLE001 - unreadable: the question stays
        return None
    if matrix.ndim != 2 or matrix.shape[1] < 2 or matrix.size == 0 or not np.isfinite(matrix).all():
        return None
    whole = np.abs(matrix - np.round(matrix)) <= 1e-9
    nonzero = matrix != 0
    nonzero_whole = float(whole[nonzero].mean()) if nonzero.any() else 1.0
    negatives = int((matrix < 0).sum())
    top = float(matrix.max())
    counts = (not negatives and top >= _RAW_MIN_MAX
              and (float(whole.mean()) >= _RAW_WHOLE_SHARE or nonzero_whole >= _EXPECTED_WHOLE_SHARE))
    if counts:
        words = f"{path.name} holds whole-number counts up to {top:,.0f}"
    elif negatives:
        words = f"{path.name} has {negatives:,} negative values"
    elif nonzero_whole < _EXPECTED_WHOLE_SHARE:
        words = f"{1 - nonzero_whole:.0%} of the non-zero values in {path.name} are not whole numbers"
    else:
        words = f"the largest value in {path.name} is {top:,.2f}"
    return {"counts": counts, "words": words, "samples": int(matrix.shape[1])}


def named_matrix(task: str, steps: list[str], gaps: list[str]) -> tuple[list[str], dict | None, dict[str, str]]:
    """(gaps left, record, question overrides) when the request names its expression matrix file (2026-11-30, user:
    the agent should not need to be told "raw counts" when it has the file). The file answers whether it holds raw
    counts and how many samples it has; values that are not counts keep the question, worded with what the file
    shows. Nothing changes when no such file is named or it cannot be read."""
    from ..data.paths import _resolve_user_path
    from ..normalization_request import _in_named_folder, _request_paths

    if not {"raw", "count"} & set(gaps) or "NORMALIZE-EXPRESSION" not in steps:
        return gaps, None, {}
    # The normalization's own reading of the request's paths: "the counts in /data/counts.tsv" is its matrix too.
    value = _in_named_folder(task, _request_paths(task)).get("expression_file")
    if not value:
        return gaps, None, {}
    path = _resolve_user_path(value)
    if not path.is_file() or (scale := matrix_scale(path)) is None:
        return gaps, None, {}
    answered, overrides = {}, {}
    if "raw" in gaps:
        if scale["counts"]:
            answered["raw"] = scale["words"]
        else:
            overrides["raw"] = (f"the normalizations take raw counts, and {scale['words']}, which does not read as "
                                "raw counts; do you have the raw count matrix?")
    if "count" in gaps:
        answered["count"] = f"{scale['samples']} samples in {path.name}"
    left = [gap for gap in gaps if gap not in answered]
    return left, {"named_file": value, "answered_by_file": answered, "file_says": scale["words"]}, overrides


def adjust(task: str, steps: list[str], gaps: list[str], ask_text: dict[str, str] | None = None,
           ) -> tuple[list[str], dict | None, str | None]:
    """(gaps left, record, offer question or None) for an R15 DO turning into a question; `ask_text` words the gaps
    a folder does not answer (`required_conditions.ASK_TEXT`)."""
    from ..interpretation.input_bindings import request_input_bindings
    from ..settings import PROJECT_ROOT

    file_gaps = [gap for gap in gaps if gap in FILE_CONDITIONS]
    action = _action(steps)
    matrix_only = _matrix_only(steps, file_gaps)
    if not file_gaps or (action is None and not matrix_only):
        return gaps, None, None

    def find(root: Path, inside: bool = False) -> list:
        if matrix_only:
            return _matrix_folders(root, steps, inside=inside)
        return _bundles(action, root)

    named = request_input_bindings(task).directory
    if named is not None:
        inside = [bundle for bundle in find(named, inside=True) if _folder_of(bundle) == named.resolve()]
        if len(inside) != 1:
            return gaps, None, None
        cover = covered(inside[0], steps)
        left = [gap for gap in gaps if gap not in cover]
        return left, {"named_folder": str(named), "answered_by_files": {gap: cover[gap] for gap in gaps if gap in cover}}, None
    offers = [(bundle, cover) for bundle in find(PROJECT_ROOT / "data")
              if set(file_gaps) <= set(cover := covered(bundle, steps))][:_MAX_OFFERED]
    if not offers:
        return gaps, None, None
    lines = [FOUND_HEAD, *(_summary(bundle, cover) for bundle, cover in offers)]
    lines.append("Use this folder? Reply yes, or give the paths of your own files." if len(offers) == 1 else
                 "Reply with the folder to use, or give the paths of your own files.")
    if other := [gap for gap in gaps if gap not in FILE_CONDITIONS]:
        lines += ["Also tell me:", *(f"- {(ask_text or {}).get(gap, gap)}" for gap in other)]
    record = {"offered_folders": [line[2:].split(":", 1)[0] for line in lines[1:1 + len(offers)]]}
    return gaps, record, "\n".join(lines)


def offered_folders(question: str) -> list[str]:
    """The folders an offer lists, in order (none when the question is no offer)."""
    if FOUND_HEAD not in (question or ""):
        return []
    return re.findall(r"^- ([^\s:]+): ", question.split(FOUND_HEAD, 1)[1], flags=re.MULTILINE)


def chosen_folder(question: str, reply: str) -> str | None:
    """The one folder an offer named, when the reply is a bare yes to it."""
    if FOUND_HEAD not in (question or ""):
        return None
    folders = offered_folders(question)
    words = re.findall(r"[\w']+", (reply or "").casefold())
    return folders[0] if len(folders) == 1 and words and words[0] in _YES and len(words) <= 4 else None


def with_chosen_folder(question: str, reply: str) -> str:
    """The reply with the offered folder written out when it is a bare yes to it ("yes" -> "yes, use the files in
    data/x"), so the next reading and the planner both see the folder the user chose."""
    folder = chosen_folder(question, reply)
    return f"{reply.strip()}, use the files in {folder}" if folder else reply
