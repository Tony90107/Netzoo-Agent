"""Inputs a step's plan finds or leaves out by what the text and the files say (2026-11-29, live SCORPION -> PORCUPINE).

- A SCORPION run with networks per group needs the table that labels the cells: "one SCORPION network per sample" read
  group_by=sample, but cell_metadata.tsv beside the matrix was never looked for (only required inputs were), and the
  plan stopped at "group_by needs a cell_metadata_file". The one table that names the matrix's cells and holds the
  group_by columns is offered, found by content (`data.scorpion.cell_metadata_for`).
- A file the text labels as an input this step does not take belongs to another step: the previous step's
  confirmation ("CONFIRMED_INPUT_cell_metadata_file=.../cell_metadata.tsv") travelled into PORCUPINE's turn, was read as
  a file the user named without a role, and became PORCUPINE's GMT, labelled "provided".
- A path in the folder the request names, whose file name the request writes, is the user's: "counts ... are in
  data/porcupine-demo-ov (tcga_ov_40_raw_counts.tsv)" gave SNAIL data/porcupine-demo-ov/tcga_ov_40_raw_counts.tsv, which
  is not written out as one string, so the planner dropped it as a guess and planned on the bare, missing name.
"""

from __future__ import annotations

import re


def scorpion_cell_table(decision) -> tuple[str, str] | None:
    """(path, reason) of the cell table a SCORPION run with group_by needs and does not have, when exactly one fits."""
    from ..data.scorpion import cell_metadata_for
    from ..presentation import _display_path

    group_by = list(getattr(decision, "group_by", None) or [])
    matrix = getattr(decision, "cell_expression_file", None)
    if decision.action != "run_scorpion" or not group_by or not matrix or getattr(decision, "cell_metadata_file", None):
        return None
    table = cell_metadata_for(matrix, group_by)
    if table is None:
        return None
    return _display_path(table), (f"The table beside the cell matrix that labels its cells and has the "
                                  f"{', '.join(group_by)} column, recognised by its contents.")


def labelled_for_other_input(path: str, input_fields, task: str) -> bool:
    """The text labels `path` only as inputs this step does not take ("SCORPION.cell_metadata_file=..." held for a
    chain's later step)."""
    labelled = {field for field, value in re.findall(r"(?:\.|\b)([a-z_]+)=([^\s;]+)", task or "")
                if value.rstrip(".,") == str(path).rstrip(".,")}
    return bool(labelled) and not labelled & set(input_fields)


def named_in_folder(path, folder, task: str) -> bool:
    """`path` is a file the request names by its bare name inside the one folder it names."""
    from pathlib import Path

    from ..data.paths import _resolve_user_path

    if folder is None or not path:
        return False
    resolved = _resolve_user_path(str(path)).resolve()
    name = re.escape(resolved.name)
    return (resolved.parent == Path(folder).resolve() and resolved.is_file()
            and re.search(rf"(?<![\w./-]){name}(?![\w-])", task or "") is not None)


def confirmation_carried(context) -> dict[str, str]:
    """Repair 4.2: files the agent found that a missing-input answer leaves to be confirmed, with their values."""
    confirmation = getattr(context, "confirmation", None)
    return dict(confirmation.carried) if confirmation is not None else {}


def confirmation_inputs(context) -> tuple[dict[str, str], dict[str, str], set[str], set[str]]:
    """Repair phase 3: (approved inputs, corrected inputs, selected fields, defaulted fields) from the turn's
    InputConfirmation; all empty on any other turn."""
    confirmation = getattr(context, "confirmation", None)
    if confirmation is None:
        return {}, {}, set(), set()
    inputs = dict(confirmation.inputs)
    return ((inputs, {}) if confirmation.approved else ({}, inputs)) + (set(confirmation.selected),
                                                                         set(confirmation.defaulted))
