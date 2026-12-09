"""Coherent autonomous dataset discovery for multi-file NetZoo workflows."""

from __future__ import annotations

import re

import os
from dataclasses import dataclass
from pathlib import Path

from workflow_registry import REQUIRED_INPUTS

from ..presentation import _display_path
from ..settings import INPUT_ROLE_FIELDS
from .discovery import candidate_keywords, top_named_files
from .inspection import LIONESS_MIN_SAMPLES, expression_sample_count as _expression_sample_count
from .paths import _resolve_user_path
from .otter import inspect_otter_inputs_impl
from .giraffe import inspect_giraffe_inputs_impl
from .tables import _inspect_panda_inputs_impl
from .sambar import inspect_sambar_inputs_impl
from .porcupine import inspect_porcupine_inputs_impl
from .scorpion import inspect_scorpion_inputs_impl

__all__ = [
    "BundleDiscovery",
    "discover_bundle_candidates",
    "discover_coherent_bundles",
    "discover_coherent_bundle",
]


MULTI_FILE_ACTIONS = frozenset(
    {
        "run_panda",
        "run_puma",
        "run_lioness_panda",
        "run_lioness_puma",
        "run_sambar",
        "run_porcupine",
        "run_scorpion",
        "run_otter",
        "run_giraffe",
    }
)
MAX_DIRECTORY_DEPTH = 4
MAX_VISITED_FILES = 2_000


@dataclass(frozen=True, slots=True)
class BundleDiscovery:
    values: dict[str, str]
    bundle_id: str
    reason: str
    candidates_by_field: dict[str, list[str]]
    missing_fields: tuple[str, ...] = ()


def _candidate_directories(action: str, nearby: Path) -> list[Path]:
    root = nearby.expanduser().resolve()
    if root.is_file():
        root = root.parent
    directories: set[Path] = set()
    visited = 0
    if not root.is_dir():
        return []
    for directory, child_directories, filenames in os.walk(
        root,
        topdown=True,
        followlinks=False,
    ):
        directory_path = Path(directory)
        depth = len(directory_path.relative_to(root).parts)
        child_directories[:] = sorted(
            child
            for child in child_directories
            if not (directory_path / child).is_symlink()
        )
        if depth >= MAX_DIRECTORY_DEPTH:
            child_directories.clear()
        for filename in filenames:
            visited += 1
            if visited > MAX_VISITED_FILES:
                break
            path = directory_path / filename
            if (
                path.is_file()
                and not path.is_symlink()
                and path.suffix.casefold() in {".tsv", ".tab", ".txt", ".csv", ".gmt"}
            ):
                directories.add(directory_path.resolve())
        if visited > MAX_VISITED_FILES:
            break
    return sorted(directories, key=str)


def _content_verified_completion(
    action: str,
    directory: Path,
    values: dict[str, str],
    input_fields: list[str],
) -> tuple[str, str] | None:
    """Fill one unlabelled role only when its full bundle validates uniquely."""
    if action == "run_otter":
        # OTTER has a conditional source role (expression or co-expression), so
        # guessing an unlabelled file here could silently choose the wrong source.
        return None
    missing = [field_name for field_name in input_fields if field_name not in values]
    if len(missing) != 1:
        return None

    field_name = missing[0]
    if not directory.is_dir():
        return None
    selected = {
        _resolve_user_path(value).resolve()
        for value in values.values()
        if value
    }
    candidates = [
        path
        for path in directory.iterdir()
        if path.is_file()
        and not path.is_symlink()
        and path.suffix.casefold() in {".tsv", ".tab", ".txt", ".csv", ".gmt"}
        and path.resolve() not in selected
    ]
    verified: list[Path] = []
    for candidate in candidates:
        trial = {**values, field_name: _display_path(candidate)}
        if action == "run_sambar":
            required = ("mutation_file", "exon_size_file", "cancer_gene_file", "pathway_file")
            if not all(trial.get(name) for name in required):
                continue
            _, valid = inspect_sambar_inputs_impl(*(trial[name] for name in required))
            if valid:
                verified.append(candidate)
            continue
        if action == "run_scorpion":
            if not all(trial.get(name) for name in ("cell_expression_file", "motif_file", "ppi_file")):
                continue
            if field_name == "cell_expression_file" and not looks_single_cell(candidate):
                continue
            _, valid = inspect_scorpion_inputs_impl(trial["cell_expression_file"], trial["motif_file"], trial["ppi_file"])
            if valid:
                verified.append(candidate)
            continue
        if action == "run_porcupine":
            if not all(trial.get(name) for name in ("sample_network_file", "pathway_file")):
                continue
            _, valid = inspect_porcupine_inputs_impl(trial["sample_network_file"], trial["pathway_file"])
            if valid:
                verified.append(candidate)
            continue
        if action == "run_giraffe":
            if not all(
                trial.get(required)
                for required in ("expression_file", "motif_file", "ppi_file")
            ):
                continue
            _, valid = inspect_giraffe_inputs_impl(
                trial["expression_file"],
                trial["motif_file"],
                trial["ppi_file"],
            )
            if valid:
                verified.append(candidate)
            continue
        if not all(
            trial.get(required)
            for required in ("expression_file", "motif_file", "ppi_file")
        ):
            continue
        _, valid, _ = _inspect_panda_inputs_impl(
            trial["expression_file"],
            trial["motif_file"],
            trial["ppi_file"],
            trial.get("mirna_file", ""),
        )
        if valid:
            verified.append(candidate)
    if len(verified) != 1:
        return None
    return field_name, _display_path(verified[0])


# 2026-11-28 (user: "the file name is wrong but the content is right: it should still be picked"): when two or more
# roles have no fitting file name, or the files whose names fit do not validate together, every assignment of the
# folder's files to the open roles that their first lines allow is checked with the workflow's own validator, and one
# is taken only when exactly one validates. A tie, or more files than the bounds below, is left for the user.
MAX_CONTENT_FILES = 12
MAX_CONTENT_TRIALS = 48
_MATRIX_ROLES = frozenset({"expression_file", "cell_expression_file"})
_EDGE_ROLES = frozenset({"motif_file", "ppi_file"})


def _is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def _shape_roles(path: Path) -> frozenset[str]:
    """The input roles a table's first lines allow (a cheap filter; the workflow's validator decides)."""
    if path.suffix.casefold() == ".gmt":
        return frozenset({"pathway_file"})
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            lines = [line.rstrip("\r\n") for _, line in zip(range(8), handle) if line.strip()]
    except OSError:
        return frozenset()
    rows = [line.split("\t") if "\t" in line else line.split(",") if path.suffix.casefold() == ".csv"
            else line.split() for line in lines]
    data = rows[1:] if len(rows) > 2 else rows  # the first row may be a header
    shapes = set()
    for row in data:
        leading = next((index for index, value in enumerate(row) if _is_number(value.strip())), len(row))
        if not all(_is_number(value.strip()) for value in row[leading:]):
            return frozenset()
        shapes.add((leading, len(row) - leading))
    if len(shapes) != 1 and not all(numbers == 0 for _, numbers in shapes):
        return frozenset()
    leading, numbers = next(iter(shapes))
    if leading == 1 and numbers >= 2:
        return _MATRIX_ROLES
    if leading == 2 and numbers == 1:
        return _EDGE_ROLES
    if leading == 2 and numbers >= 2:
        return frozenset({"sample_network_file"})
    if numbers == 0 and all(len(row) >= 3 for row in data):
        return frozenset({"pathway_file"})
    return frozenset()


_TEN_X = ("matrix.mtx", "matrix.mtx.gz")
SINGLE_CELL_MIN_ZEROS = 0.5
"""A table found (not named) as SCORPION's cell matrix must be sparse: single-cell counts are mostly zeros (the
shipped 10x toy: 92%), bulk counts are not (TCGA-OV 40 tumours: 0.5%), and SCORPION refuses bulk expression. Live
check 2026-11-28: without this the bulk matrix of data/porcupine-demo-ov was offered as a single-cell matrix."""


def looks_single_cell(path: Path) -> bool:
    """A 10x Matrix Market directory, or a table that reads as cells (phase 6, 2026-12-01: sparsity alone took a
    mutation table, 97% zeros with counts up to 9, for a cells matrix): at least half its values zero, none negative,
    some above 1, and its columns are cells -- barcode-like names, or a table beside it that lists them (cell
    metadata, which SCORPION needs anyway). Used only to find files; a file the user names is checked by SCORPION."""
    if path.is_dir():
        return any((path / name).is_file() for name in _TEN_X)
    try:
        import pandas as pd

        frame = pd.read_csv(path, sep=None, engine="python", index_col=0, nrows=2000)
        values = frame.apply(pd.to_numeric, errors="coerce").to_numpy()
    except Exception:  # noqa: BLE001 - unreadable: not a matrix to offer
        return False
    import numpy as np

    finite = values[np.isfinite(values)]
    sparse = (finite.size > 0 and float((finite == 0).mean()) >= SINGLE_CELL_MIN_ZEROS and bool((finite > 1).any())
              and not bool((finite < 0).any()))
    return sparse and (_barcode_columns(frame.columns) or _cells_listed_beside(path, frame.columns))


_BARCODE = re.compile(r"(?:^|[_:-])[ACGT]{10,}(?:-\d+)?$")


def _barcode_columns(columns) -> bool:
    """Most column names end in a cell barcode (10x: AAACCTGAGAAACCAT-1)."""
    names = [str(name) for name in columns]
    return bool(names) and sum(bool(_BARCODE.search(name)) for name in names) >= 0.8 * len(names)


def _cells_listed_beside(table: Path, columns) -> bool:
    """A table beside this one lists at least half its columns in its first column (a cell metadata table)."""
    import pandas as pd

    names = {str(name) for name in columns}
    if not names:
        return False
    for other in sorted(table.parent.iterdir()):
        if other == table or not other.is_file() or other.suffix.casefold() not in (".tsv", ".csv", ".txt", ".tab"):
            continue
        try:
            ids = set(pd.read_csv(other, sep=None, engine="python", usecols=[0]).iloc[:, 0].astype(str))
        except Exception:  # noqa: BLE001
            continue
        if len(names & ids) >= 0.5 * len(names):
            return True
    return False


def _ten_x_directory(directory: Path) -> Path | None:
    """The one 10x Matrix Market directory inside `directory`, if exactly one."""
    found = [child for child in sorted(directory.iterdir()) if child.is_dir() and not child.is_symlink()
             and looks_single_cell(child)] if directory.is_dir() else []
    return found[0] if len(found) == 1 else None


def _bundle_validates(action: str, values: dict[str, str]) -> bool:
    """The workflow's own check of one complete set (identity across files; the gene authority is left to preflight)."""
    try:
        if action == "run_sambar":
            return inspect_sambar_inputs_impl(values["mutation_file"], values["exon_size_file"],
                                              values["cancer_gene_file"], values["pathway_file"])[1]
        if action == "run_scorpion":
            return inspect_scorpion_inputs_impl(values["cell_expression_file"], values["motif_file"],
                                                values["ppi_file"])[1]
        if action == "run_porcupine":
            return inspect_porcupine_inputs_impl(values["sample_network_file"], values["pathway_file"])[1]
        if action == "run_giraffe":
            return inspect_giraffe_inputs_impl(values["expression_file"], values["motif_file"], values["ppi_file"])[1]
        return _inspect_panda_inputs_impl(values["expression_file"], values["motif_file"], values["ppi_file"],
                                          values.get("mirna_file", ""), check_gene_authority=False)[1]
    except (KeyError, OSError, ValueError):
        return False


def _content_assignment(
    action: str,
    directory: Path,
    values: dict[str, str],
    open_fields: list[str],
) -> dict[str, str] | None:
    """The one assignment of the folder's files to `open_fields` that validates with `values`, or None."""
    from itertools import permutations

    if action == "run_otter" or not open_fields or not directory.is_dir():
        return None
    taken = {_resolve_user_path(value).resolve() for field, value in values.items()
             if value and field not in open_fields}
    files = sorted(path for path in directory.iterdir()
                   if path.is_file() and not path.is_symlink() and path.resolve() not in taken
                   and path.suffix.casefold() in {".tsv", ".tab", ".txt", ".csv", ".gmt"})
    if len(files) > MAX_CONTENT_FILES:
        return None
    roles = {path: _shape_roles(path) for path in files}
    trials = [dict(zip(open_fields, chosen)) for chosen in permutations(files, len(open_fields))
              if all(field in roles[path] for field, path in zip(open_fields, chosen))
              and ("cell_expression_file" not in open_fields
                   or looks_single_cell(chosen[open_fields.index("cell_expression_file")]))]
    if not trials or len(trials) > MAX_CONTENT_TRIALS:
        return None
    fixed = {field: value for field, value in values.items() if field not in open_fields}
    valid = [trial for trial in trials
             if _bundle_validates(action, {**fixed, **{field: _display_path(path) for field, path in trial.items()}})]
    if len(valid) != 1:
        return None
    return {field: _display_path(path) for field, path in valid[0].items()}


def _bundle_in_directory(
    action: str,
    directory: Path,
    explicit_inputs: dict[str, str],
) -> BundleDiscovery | None:
    if action == "run_otter":
        source_field = (
            "coexpression_file"
            if explicit_inputs.get("coexpression_file")
            else "expression_file"
        )
        input_fields = [source_field, "motif_file", "ppi_file"]
    else:
        input_fields = [
            field_name
            for field_name in REQUIRED_INPUTS[action]
            if field_name in INPUT_ROLE_FIELDS
        ]
    values = dict(explicit_inputs)
    candidates_by_field: dict[str, list[str]] = {}
    ambiguous_fields: dict[str, list[str]] = {}
    content_verified_fields: list[str] = []
    for field_name in input_fields:
        if field_name in values:
            candidates_by_field[field_name] = [values[field_name]]
            continue
        keywords = candidate_keywords(action, field_name)
        top = top_named_files(directory, keywords)
        if not top:
            continue
        if len(top) > 1:
            # Equally good names: never pick one silently; leave the field open
            # and name the candidates so the user chooses.
            candidates_by_field[field_name] = [_display_path(path) for path in top]
            ambiguous_fields[field_name] = candidates_by_field[field_name]
            continue
        candidate = top[0]
        rendered = _display_path(candidate)
        values[field_name] = rendered
        candidates_by_field[field_name] = [rendered]

    if action == "run_scorpion" and "cell_expression_file" not in explicit_inputs:
        # A table found by name is SCORPION's cell matrix only when it is sparse; a 10x directory is one too.
        named = values.get("cell_expression_file")
        if named and not looks_single_cell(_resolve_user_path(named)):
            values.pop("cell_expression_file")
            candidates_by_field.pop("cell_expression_file", None)
        if "cell_expression_file" not in values and (ten_x := _ten_x_directory(directory)) is not None:
            values["cell_expression_file"] = _display_path(ten_x)
            candidates_by_field["cell_expression_file"] = [values["cell_expression_file"]]

    content_completion = _content_verified_completion(
        action,
        directory,
        values,
        input_fields,
    )
    if content_completion is not None:
        field_name, value = content_completion
        values[field_name] = value
        candidates_by_field[field_name] = [value]
        content_verified_fields.append(field_name)
    still_open = [field_name for field_name in input_fields if field_name not in values]
    if len(still_open) >= 2 and (assigned := _content_assignment(action, directory, values, still_open)):
        values.update(assigned)
        candidates_by_field.update({field_name: [value] for field_name, value in assigned.items()})
        content_verified_fields.extend(assigned)

    missing_fields = tuple(
        field_name for field_name in input_fields if field_name not in values
    )
    resolved_directory = directory.resolve()
    if missing_fields:
        if "lioness" in action and values.get("expression_file"):
            sample_count, _ = _expression_sample_count(values["expression_file"])
            if sample_count < LIONESS_MIN_SAMPLES:
                return None
        return BundleDiscovery(
            values=values,
            bundle_id=f"directory:{resolved_directory}",
            reason=(
                f"Found a partial input bundle in {resolved_directory}; missing "
                + ", ".join(missing_fields)
                + "."
                + "".join(
                    f" Several files fit {field_name} equally well ({', '.join(paths)}); choose one."
                    for field_name, paths in ambiguous_fields.items()
                    if field_name in missing_fields
                )
            ),
            candidates_by_field=candidates_by_field,
            missing_fields=missing_fields,
        )
    if action == "run_sambar":
        _, valid = inspect_sambar_inputs_impl(
            values["mutation_file"], values["exon_size_file"],
            values["cancer_gene_file"], values["pathway_file"],
        )
    elif action == "run_scorpion":
        _, valid = inspect_scorpion_inputs_impl(
            values["cell_expression_file"], values["motif_file"], values["ppi_file"],
        )
    elif action == "run_porcupine":
        _, valid = inspect_porcupine_inputs_impl(values["sample_network_file"], values["pathway_file"])
    elif action == "run_otter":
        _, valid = inspect_otter_inputs_impl(
            values.get("expression_file", ""),
            values.get("coexpression_file", ""),
            values["motif_file"],
            values["ppi_file"],
        )
    elif action == "run_giraffe":
        _, valid = inspect_giraffe_inputs_impl(
            values["expression_file"],
            values["motif_file"],
            values["ppi_file"],
        )
    else:
        # Discovery answers "which directories hold a coherent input set", so
        # it checks structure and cross-file identity only. Querying the gene
        # authority once per candidate directory turned listing candidates into
        # hundreds of network calls, and the chosen bundle is validated in full
        # by preflight anyway -- both after planning and again at /execute.
        _, valid, _ = _inspect_panda_inputs_impl(
            values["expression_file"],
            values["motif_file"],
            values["ppi_file"],
            values.get("mirna_file", ""),
            check_gene_authority=False,
        )
    if not valid and action != "run_otter":
        # The files whose names fit do not validate together (a "motif.tsv" that holds something else): the roles the
        # request did not give are filled from the folder's contents instead, when exactly one assignment validates.
        open_fields = [field_name for field_name in input_fields if field_name not in explicit_inputs]
        assigned = _content_assignment(action, directory, dict(explicit_inputs), open_fields)
        if assigned is None:
            return None
        values.update(assigned)
        candidates_by_field.update({field_name: [value] for field_name, value in assigned.items()})
        content_verified_fields = list(assigned)
    elif not valid:
        return None
    if "lioness" in action:
        sample_count, _ = _expression_sample_count(values["expression_file"])
        if sample_count < LIONESS_MIN_SAMPLES:
            return None

    return BundleDiscovery(
        values=values,
        bundle_id=f"directory:{resolved_directory}",
        reason=(
            f"Selected one complete validated dataset bundle from {resolved_directory}."
            + (
                " The "
                + ", ".join(content_verified_fields)
                + (" role was" if len(content_verified_fields) == 1 else " roles were")
                + " verified from file contents: no file name identified "
                + ("it" if len(content_verified_fields) == 1 else "them")
                + ", or the files named for "
                + ("it" if len(content_verified_fields) == 1 else "them")
                + " did not fit the rest of the set."
                if content_verified_fields
                else ""
            )
        ),
        candidates_by_field=candidates_by_field,
    )


def discover_coherent_bundle(
    action: str,
    nearby: Path,
    explicit_inputs: dict[str, str],
) -> BundleDiscovery | None:
    """Select exactly one complete compatible bundle, or decline to guess."""
    valid = discover_coherent_bundles(action, nearby, explicit_inputs)
    return valid[0] if len(valid) == 1 else None


def discover_coherent_bundles(
    action: str,
    nearby: Path,
    explicit_inputs: dict[str, str],
) -> list[BundleDiscovery]:
    """Return all complete compatible bundles for an interactive choice list."""
    return [
        bundle
        for bundle in discover_bundle_candidates(action, nearby, explicit_inputs)
        if not bundle.missing_fields
    ]


def discover_bundle_candidates(
    action: str,
    nearby: Path,
    explicit_inputs: dict[str, str],
) -> list[BundleDiscovery]:
    """Return coherent complete and partial bundles without mixing directories."""
    if action not in MULTI_FILE_ACTIONS:
        return []
    anchor_parents = {
        _resolve_user_path(value).parent.resolve() for value in explicit_inputs.values()
    }
    if len(anchor_parents) > 1:
        return []
    directories = (
        sorted(anchor_parents, key=str)
        if anchor_parents
        else _candidate_directories(action, nearby)
    )
    candidates = [
        bundle
        for directory in directories
        if (
            bundle := _bundle_in_directory(
                action,
                directory,
                explicit_inputs,
            )
        )
    ]
    return sorted(
        candidates,
        key=lambda item: (len(item.missing_fields), item.bundle_id),
    )
