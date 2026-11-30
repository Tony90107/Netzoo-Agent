"""The next step of a multi-step request, once the step before it has run (2026-11-28).

App live 2026-11-27 ("Raw RNA-seq counts from 40 ovarian tumours. Which pathways vary most between patients?", the
user chose data/porcupine-demo-ov): SNAIL ran, then LIONESS-PANDA asked for a motif and a PPI prior again, because
the next step saw only SNAIL's output folder, never the folder the user chose; after LIONESS-PANDA nothing offered
PORCUPINE at all. Here, in code:

- the folder the user's data came from is followed back through each step's outputs (a normalized matrix's
  `.normalization.json` names the matrix it was made from);
- the next step's other inputs are taken from that folder when its files validate together with the output just made
  (`data.bundles._bundle_in_directory`, the planner's own check), otherwise left for the user, as before;
- the steps after it and the settings the request gave them travel with it (`then_action`, `later_actions`,
  `chain_settings`), so each step offers the next until the request's last step has run.

Second round (2026-11-28, user: the chain must work for all six packages, not one request): what each finished step
makes is read from its registry fields (`PRODUCES`), and goes to the next step when that step takes it, otherwise to
the first later step that does, kept in `chain_settings` as "<WORKFLOW>.<input field>" (SNAIL -> SPONGE ->
LIONESS-PANDA: the normalized matrix waits while SPONGE runs). The folder the user's data is in also travels
("CHAIN.data_folder") for a chain whose first step reads none of the user's files (SPONGE first).
"""

from __future__ import annotations

import json
from pathlib import Path

from workflow_registry import ACTION_DEFINITIONS

#: What a finished step makes, as the input field a later step reads it as: (output field, file inside it when the
#: output is a folder, input field). Only the six packages' handoffs the registry and the contracts allow: a PANDA
#: network is one aggregate network, not a PORCUPINE input, so PANDA hands nothing on.
PRODUCES: dict[str, tuple[tuple[str, str | None, str], ...]] = {
    "normalize_expression": (("output_file", None, "expression_file"), ("output_file", None, "table_file")),
    "build_priors": (("output_dir", "motif_prior.tsv", "motif_file"), ("output_dir", "ppi_prior.tsv", "ppi_file")),
    "run_lioness_panda": (("lioness_output", None, "sample_network_file"), ("lioness_output", None, "table_file")),
    "run_scorpion": (("output_dir", "scorpion_networks.tsv", "sample_network_file"),
                     ("output_dir", "scorpion_networks.tsv", "table_file")),
    # 2026-11-30: PCA, t-SNE or UMAP (DIMENSION-REDUCTION) reads any numeric table; PORCUPINE's is its pathways x
    # samples PC1 scores.
    "run_porcupine": (("output_dir", "porcupine_pc1_sample_scores.tsv", "table_file"),),
}
DATA_FOLDER = "CHAIN.data_folder"
PREP_LIKE = ("build_priors", "normalize_expression", "reduce_dimensions")
"""Steps planned from typed text (follow_up.chain_next_task), not as a workflow continuation."""
_SOURCE_FIELDS = ("expression_file", "sample_network_file", "cell_expression_file", "motif_file")
_MAX_HOPS = 4


def takes(action: str, field: str) -> bool:
    """Whether `action` reads the input file `field` (settings are not inputs here)."""
    from workflow_registry import REQUIRED_INPUTS

    from ..settings import INPUT_ROLE_FIELDS

    definition = ACTION_DEFINITIONS.get(action)
    return (bool(definition) and field in INPUT_ROLE_FIELDS
            and field in (*REQUIRED_INPUTS.get(action, ()), *definition.optional_inputs))


def produced(decision) -> dict[str, str]:
    """What the finished step made: {input field a later step reads it as: path}."""
    out = {}
    for output_field, name, input_field in PRODUCES.get(decision.action, ()):
        if value := getattr(decision, output_field, None):
            out[input_field] = str(Path(value) / name) if name else str(value)
    return out


def source_folder(path: str | None) -> Path | None:
    """The folder the data at `path` came from: a normalized matrix is followed back to the matrix it was made from."""
    from ..data.paths import _resolve_user_path

    if not path:
        return None
    current = _resolve_user_path(path)
    for _ in range(_MAX_HOPS):
        sidecar = current.with_name(current.name + ".normalization.json")
        try:
            origin = json.loads(sidecar.read_text(encoding="utf-8")).get("expression_file") if sidecar.is_file() else None
        except (OSError, ValueError):
            origin = None
        if not origin:
            break
        current = _resolve_user_path(origin)
    folder = current.parent
    return folder if folder.is_dir() else None


def _decision_source(decision) -> Path | None:
    found = next((folder for field in _SOURCE_FIELDS
                  if (folder := source_folder(getattr(decision, field, None))) is not None), None)
    if found is None and (named := decision.chain_settings.get(DATA_FOLDER)):
        from ..data.paths import _resolve_user_path

        folder = _resolve_user_path(named)
        found = folder if folder.is_dir() else None
    return found


def next_inputs(decision, next_action: str, produced: dict[str, str]) -> dict[str, str]:
    """`produced` (the finished step's output, as the next step's input) plus the next step's other inputs from the
    folder the data came from, when they validate together; only `produced` otherwise."""
    from ..data.bundles import MULTI_FILE_ACTIONS, _bundle_in_directory
    from ..settings import INPUT_ROLE_FIELDS

    folder = _decision_source(decision)
    if folder is None or next_action not in MULTI_FILE_ACTIONS:
        return dict(produced)
    try:
        bundle = _bundle_in_directory(next_action, folder, dict(produced))
    except Exception:  # noqa: BLE001 - an unreadable folder offers nothing; the planner asks as before
        return dict(produced)
    if bundle is None or bundle.missing_fields:
        return dict(produced)
    found = {field: str(value) for field, value in bundle.values.items() if field in INPUT_ROLE_FIELDS}
    return {**found, **produced}


def _typed(action: str, name: str, value: str):
    control = next((item for item in ACTION_DEFINITIONS[action].controls if item.name == name), None)
    if control is None:
        return None
    try:
        if control.control_type == "integer":
            return int(float(value))
        if control.control_type == "number":
            return float(value)
        if control.control_type == "boolean":
            return str(value).strip().casefold() in ("true", "yes", "on", "1")
    except ValueError:
        return None
    return value


def next_parameters(decision, next_action: str) -> dict:
    """The chain after `next_action` (its own then_action and later_actions), the settings the request gave it, and
    what this step made for a step after it (kept in chain_settings until that step is planned)."""
    later = [action for action in decision.later_actions if action != next_action]
    workflow = ACTION_DEFINITIONS[next_action].workflow
    parameters: dict = {"chain_step": (decision.chain_step or 1) + 1}
    if later:
        parameters["then_action"] = later[0]
        if later[1:]:
            parameters["later_actions"] = later[1:]
    rest = {}
    for name, value in decision.chain_settings.items():
        owner, _, control = name.partition(".")
        if owner == workflow and (typed := _typed(next_action, control, value)) is not None:
            parameters[control] = typed
        elif owner == workflow and next_action in PREP_LIKE and not takes(next_action,
                                                                                                          control):
            parameters[control] = value  # a preparation step's option, written into its typed text (chain_next_task)
        elif owner != workflow:
            rest[name] = value  # an input this step takes is carried as one (produced_input), not as a setting
    for field, value in produced(decision).items():
        if takes(next_action, field):
            continue
        if waiting := next((action for action in later if takes(action, field)), None):
            rest.setdefault(f"{ACTION_DEFINITIONS[waiting].workflow}.{field}", value)
    if rest:
        parameters["chain_settings"] = rest
    return parameters


def produced_input(decision, next_action: str) -> dict[str, str]:
    """The inputs of `next_action` the chain already holds: what this step made that it reads, and what an earlier
    step made for it (SNAIL's matrix after SPONGE)."""
    workflow = ACTION_DEFINITIONS[next_action].workflow
    waiting = {name.split(".", 1)[1]: value for name, value in decision.chain_settings.items()
               if name.startswith(workflow + ".") and takes(next_action, name.split(".", 1)[1])}
    return {**waiting, **{field: value for field, value in produced(decision).items() if takes(next_action, field)}}
