"""Ordered workflow-input evidence construction."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from workflow_registry import ACTION_DEFINITIONS

from .context import _PlanningContext
from .found_inputs import confirmation_carried, confirmation_inputs, named_in_folder, scorpion_cell_table
from ..data.bonobo import bonobo_artifact_paths, load_bonobo_inputs
from ..data.bundles import MULTI_FILE_ACTIONS, discover_bundle_candidates
from ..data.content_mapping import detect_role_mismatches, infer_input_roles
from ..data.discovery import is_shipped_data
from ..data.gene_repair_hints import suggest_gene_corrections
from ..data.gene_validation import UNRECOGNIZED_PHRASE
from ..data.preflight import validate_workflow_inputs
from .. import settings
from ..contracts import InputEvidence, OUTPUT_ROLE_FIELDS, PROJECT_ROOT, _is_demo_request
from ..interpretation import (
    _candidate_keywords,
    _choose_unambiguous_candidate,
    _mentions_unspecified_data_directory,
    _task_path,
    discover_demo_bundle,
    reusable_episode_inputs,
)
from ..routing import (
    _default_lioness_outputs,
    _default_network_output,
    _find_candidate_files,
)
from ..data.paths import _resolve_user_path
from ..interpretation.input_bindings import request_input_bindings
from ..session_outputs import session_output_dir

__all__: list[str] = []

_FILE_INPUT_FIELDS = frozenset(
    {
        "expression_file",
        "design_file",
        "groups_file",
        "gene_lengths_file",
        "batch_file",
        "motif_file",
        "ppi_file",
        "mirna_file",
        "coexpression_file",
        "network_file",
        "mutation_file",
        "exon_size_file",
        "cancer_gene_file",
        "pathway_file",
        "omics_layer_1",
        "omics_layer_2",
        "cell_expression_file",
        "cell_metadata_file",
        "metadata_file",  # DIMENSION-REDUCTION: the table the points are coloured from (2026-12-06)
    }
)


def _apply_bonobo_parameter_bindings(context: _PlanningContext) -> None:
    """Parse only explicit BONOBO parameter assignments from the user text.

    In particular, numeric-looking sample names remain strings and are checked
    against the expression header; they are never reinterpreted as positions.
    """
    if context.action != "run_bonobo":
        return
    task = context.task
    decision = context.decision
    match = re.search(
        r"(?:sample_names?|samples?)\s*=\s*([^;\n]+)", task, flags=re.IGNORECASE
    )
    if match:
        raw = match.group(1).strip().split()[0].rstrip(",")
        names = [item.strip() for item in raw.split(",") if item.strip()]
        if names:
            decision.sample_names = names
    else:
        # Natural-language sample selection is a parameter binding too. Keep
        # this deliberately narrow: only identifiers containing a letter and
        # a digit are collected, so a cohort size such as "20 samples" cannot
        # become a sample name. Validation against the expression header still
        # happens in the Bonobo preflight/executor path.
        selection = re.search(
            r"(?:只|僅)?(?:分析|處理|查看|選擇|選用)"
            r"(?P<zh>[^,.;。！？!?；\n]{1,100})|"
            r"(?:analy[sz]e|process|inspect|use)\s+(?:only\s+)?"
            r"(?P<en>[^,.;。！？!?；\n]{1,100})",
            task,
            flags=re.IGNORECASE,
        )
        if selection:
            candidate_text = selection.group("zh") or selection.group("en") or ""
            names = re.findall(
                r"(?<![A-Za-z0-9_-])[A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*(?![A-Za-z0-9_-])",
                candidate_text,
            )
            if names:
                decision.sample_names = list(dict.fromkeys(names))
    format_match = re.search(
        r"(?:bonobo[_ -]?output[_ -]?format|output[_ -]?format)\s*=\s*(\.?h5|\.?hdf|\.?txt|\.?csv)",
        task,
        flags=re.IGNORECASE,
    )
    if format_match:
        value = format_match.group(1).casefold()
        decision.bonobo_output_format = value if value.startswith(".") else "." + value
    for field_name in ("sparsify", "save_pvals", "keep_in_memory", "log_transformed", "centered"):
        match = re.search(
            rf"{field_name}\s*=\s*(true|false)", task, flags=re.IGNORECASE
        )
        if match:
            setattr(decision, field_name, match.group(1).casefold() == "true")
    for field_name, decision_field in (("confidence", "bonobo_confidence"), ("delta", "delta")):
        match = re.search(rf"{field_name}\s*=\s*([0-9]*\.?[0-9]+)", task, flags=re.IGNORECASE)
        if match:
            setattr(decision, decision_field, float(match.group(1)))
    match = re.search(r"precision\s*=\s*(single|double)", task, flags=re.IGNORECASE)
    if match:
        decision.precision = match.group(1).casefold()


def _cobra_unlabeled_input_paths(task: str) -> tuple[str | None, str | None]:
    """Bind COBRA's two ordered table paths in natural-language requests."""
    if "cobra" not in task.casefold():
        return None, None
    paths = re.findall(
        r"(?<![A-Za-z0-9_.-])([A-Za-z0-9_./-]+\.(?:tsv|tab|csv|txt))(?![A-Za-z0-9_.-])",
        task,
        flags=re.IGNORECASE,
    )
    return (paths[0], paths[1]) if len(paths) >= 2 else (None, None)


_TABLE_SUFFIXES = (
    ".tsv", ".tab", ".txt", ".csv", ".gmt", ".npy", ".npz", ".bed", ".mtx",
    ".h5", ".hdf5", ".gz",
)
# A path-like token with at least one separator and no file suffix. Used only to
# recognize a directory the user typed; nothing here proposes a path.
_TASK_DIRECTORY_RE = re.compile(
    r"(?<![A-Za-z0-9_.~/-])(?P<path>[A-Za-z0-9_.~-]+(?:/[A-Za-z0-9_.~-]+)+/?)"
)


def _task_directory(task: str) -> Path | None:
    """Return the one existing directory the request names, if it names one.

    A request that says which folder holds its data ("用 data/case-1 裡的三個
    檔案") previously anchored discovery at the project data root instead,
    which scanned every dataset directory and could settle on an unrelated one.
    Two named directories are ambiguous, so neither is used.
    """
    found: list[Path] = []
    for match in _TASK_DIRECTORY_RE.finditer(task):
        token = match.group("path").rstrip("/")
        if "/" not in token or token.casefold().endswith(_TABLE_SUFFIXES):
            continue
        try:
            candidate = _resolve_user_path(token).resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if candidate.is_dir() and not candidate.is_symlink() and candidate not in found:
            found.append(candidate)
    return found[0] if len(found) == 1 else None


def _unbound_named(named_paths, bound) -> list[str]:
    """The files the request names that no role holds.

    A bare name a "same folder" binding resolved is held, and so is a file a content mapping holds by its
    resolved path.
    """
    held = {str(value) for value in bound if value}
    resolved = {_resolved(value) for value in held}
    return [path for path in named_paths
            if path not in held and _resolved(path) not in resolved
            and not any(value.endswith("/" + path) for value in held)]


_OTHER_STEP_WORDS = {"pathway_file": ("pathway", "gmt"), "motif_file": ("motif",), "ppi_file": ("ppi",)}


def _for_other_step(path: str, input_fields, task: str = "") -> bool:
    """A named file whose name says it is an input this step does not take belongs to another step of the plan.

    2026-11-27 (SNAIL -> LIONESS-PANDA -> PORCUPINE, "all three are in data/porcupine-demo-ov (motif_prior.tsv,
    ppi_prior.tsv, hallmark_pathways.gmt)"): SNAIL offered the three as its expression matrix, LIONESS-PANDA bound the
    GMT as its expression matrix (one named file for the one open role), and the named folder was never searched.
    So does a file the text labels as an input this step does not take (2026-11-29, `found_inputs`)."""
    from .found_inputs import labelled_for_other_input

    name = Path(str(path)).name.casefold()
    roles = {role for role, words in _OTHER_STEP_WORDS.items() if any(word in name for word in words)}
    return (bool(roles) and not roles & set(input_fields)) or labelled_for_other_input(path, input_fields, task)


def _resolved(value: str) -> str:
    try:
        return str(_resolve_user_path(value).resolve())
    except (OSError, RuntimeError, ValueError):
        return value


def _search_root(task: str, selections, pending_named: list[str] | tuple[str, ...] = ()) -> tuple[Path | None, bool]:
    """Where to look for inputs the request did not bind, and whether shipped demo data may be offered (M2).

    A folder the user named is searched, and its own files may be offered even when it is a shipped dataset. A
    request that names files or folders that are not there is never answered with other data: nothing is searched
    (a24b P21, P16, P24, P33 were offered toy datasets). Only a request naming none searches `data/`, and leaves
    the shipped demonstration and fixture datasets out unless it asks for a demo (AGENTS.md; a24b: 18 of 24).

    A file the request names without a role (*pending_named*) is the user's input for some role: nothing is
    searched while it is unbound, so a discovered file can never take its place (2026-11-04: "Run PANDA on
    /data/counts.tsv" proposed /data/log_expr.tsv as the expression matrix).
    """
    if pending_named:
        return None, False
    named = selections.directory or _task_directory(task)
    if named is not None:
        return named, False
    if selections.named_paths or selections.missing_directories:
        return None, False
    # 2026-11-12 (user decision): Synthetic test mode may run on the shipped toy data, as a demo request may.
    return PROJECT_ROOT / "data", _is_demo_request(task) or settings.TEST_DATA_MODE


TOY_ONLY = "The only complete input sets here are NetZoo's bundled toy data"


def toy_only_reason(directories: list[str]) -> str:
    """Planning mode, nothing of the user's found, but toy data would fit: say so and how to use it (2026-11-12).

    The old reason ("no folder with a complete, valid set") was false when a complete toy set was withheld.
    """
    listed = ", ".join(directories[:3]) + (f" and {len(directories) - 3} more" if len(directories) > 3 else "")
    return (f"{TOY_ONLY} ({listed}). Toy data is used only in Synthetic test mode: switch the mode to Synthetic "
            "test to run on it, or give the paths of your own files.")


def _toy_directories(paths) -> list[str]:
    folders = {str(_resolve_user_path(str(path)).resolve().parent.relative_to(PROJECT_ROOT.resolve())) + "/"
               for path in paths if is_shipped_data(str(path))}
    return sorted(folders)


NOT_SEARCHED = ("The folder named in your request", "Your request names", "Give the path of")
"""How `_not_searched_reason` begins, so the input wizard can show it (M2, live m2a P33)."""


def _not_searched_reason(selections, named_unbound: list[str], field_name: str) -> str:
    """Why no other data was looked for: the request named its own files or folders (M2)."""
    if selections.missing_directories:
        folders = ", ".join(selections.missing_directories)
        return (f"The folder named in your request ({folders}) does not exist, so no other data was used; "
                f"give the path of {field_name}.")
    if named_unbound:
        which = "whether it is" if len(named_unbound) == 1 else "which one is"
        return (f"Your request names {', '.join(named_unbound)}; say {which} {field_name}, or give its path. "
                "No other data was searched.")
    return f"Give the path of {field_name}; your request names its own files, so no other data was searched."


def _offerable(path: object, root: Path | None, demo: bool) -> bool:
    """A discovered file may be offered: demo data only when asked for or inside the folder the user named."""
    if demo or not is_shipped_data(str(path)):
        return True
    if root is None or root == PROJECT_ROOT / "data":
        return False
    resolved = _resolve_user_path(str(path)).resolve()
    return resolved.is_relative_to(root.resolve())


def _stated(context: _PlanningContext, field_name: str, value: object) -> bool:
    """Whether the user stated *value* for *field_name* (turn requirements)."""
    stated = context.stated.get(field_name)
    return stated is not None and str(stated) == str(value)


def _build_evidence_ledger(context: _PlanningContext) -> list[InputEvidence]:
    decision = context.decision
    task = context.task
    profile_model = context.profile
    episode_models = context.episodes
    action = context.action
    required = context.required
    _apply_bonobo_parameter_bindings(context)
    if action in {"run_dragon", "run_lioness_dragon"} and re.search(
        r"(?:omics[_ -]?layer[_ -]?3|layer\s*3|three\s+omics|3\s+omics|三種|三層|三個.*omics)",
        task,
        flags=re.IGNORECASE,
    ):
        name = "LIONESS-DRAGON" if action == "run_lioness_dragon" else "DRAGON"
        context.preflight_errors.append(
            f"{name} accepts exactly two omics layers; choose the two layers for this run. "
            "A pairwise/chained workflow is not enabled without an explicit conversion contract."
        )
    input_fields = [
        field_name
        for field_name in required
        if field_name not in {"output_file", "lioness_output", "output_dir"}
    ]
    optional_file_fields = [
        field_name
        for field_name in (
            context.workflow_spec.optional_inputs if context.workflow_spec
            else ACTION_DEFINITIONS[action].optional_inputs
        )
        if field_name in _FILE_INPUT_FIELDS
        and (getattr(decision, field_name, None) or _task_path(task, field_name)
             or field_name in confirmation_inputs(context)[0])  # an optional file the user confirmed stays
    ]
    input_fields.extend(
        field_name for field_name in optional_file_fields if field_name not in input_fields
    )
    if action == "run_otter":
        otter_sources = {
            field_name
            for field_name in ("expression_file", "coexpression_file")
            if getattr(decision, field_name, None) or _task_path(task, field_name)
        }
        if not otter_sources:
            # OTTER has a conditional source contract: expression_file is required
            # when C is computed, otherwise coexpression_file is required.
            input_fields.append("expression_file")
        else:
            input_fields.extend(
                field_name
                for field_name in otter_sources
                if field_name not in input_fields
            )
    evidence_fields = [
        *required,
        *[field_name for field_name in input_fields if field_name not in required],
    ]
    selections = request_input_bindings(task, input_fields)
    natural_bindings = {
        field: value for field, value in selections.values.items()
        if field not in selections.explicit_fields
    }
    labelled_values = {
        field: value for field, value in selections.values.items()
        if field in selections.explicit_fields
    }
    # Repair phase 3: the user's answer to the files the last plan showed, as data (contracts.InputConfirmation).
    confirmed_bindings, corrected_bindings, confirmed_selected, confirmed_defaulted = confirmation_inputs(context)
    confirmed_bindings = {name: value for name, value in confirmed_bindings.items() if name in input_fields}
    corrected_bindings = {name: value for name, value in corrected_bindings.items() if name in input_fields}
    labeled_bindings = set(labelled_values)
    protected_bindings = (
        set(natural_bindings)
        | labeled_bindings
        | set(confirmed_bindings)
        | set(corrected_bindings)
        # A normalization's files are bound by code from the request's own words (normalization_request); they
        # are not re-read from file contents as roles to confirm (live 2026-11-05).
        | ({name for name in input_fields if (value := getattr(decision, name, None)) and str(value) in task}
           if action == "normalize_expression" else set())
    )
    # COBRA's ordered two paths are a fallback applied below, after a content mapping had its say.
    cobra_expression, cobra_design = _cobra_unlabeled_input_paths(task)
    pending_named = _unbound_named(selections.named_paths, [
        *selections.values.values(), *confirmed_bindings.values(), *corrected_bindings.values(),
        # A role the decision already holds with a path written in this request (the normalization request reads
        # "the counts in /data/counts.tsv" as its matrix) is bound; a value not in the request's words is not.
        *(value for name in input_fields if (value := getattr(decision, name, None)) and str(value) in task),
    ])
    # Only inspect a directory explicitly named by the user. Router-proposed paths
    # are untrusted and must not steer content discovery into an unrelated folder.
    pending_named = [path for path in pending_named if not _for_other_step(path, input_fields, task)]
    search_root, demo_data = _search_root(task, selections, pending_named)
    # A file named without a role may still be mapped by its contents, for the user to confirm; with
    # `search_root` None the mapper chooses only among the named files, which are the user's own.
    content_bindings = {} if search_root is None and not pending_named else infer_input_roles(
        action,
        task,
        [field_name for field_name in input_fields if field_name not in protected_bindings],
        search_root,
        context.content_mapper,
    )
    content_bindings = {field_name: assignment for field_name, assignment in content_bindings.items()
                        if search_root is None or _offerable(assignment.path, search_root, demo_data)}
    inferred_input_values: set[str] = set()
    explicit_input_values: dict[str, str] = {}
    selected_fields = confirmed_selected
    defaulted_fields = confirmed_defaulted  # 2026-11-28: the session's default output, not the user's
    carried_values = confirmation_carried(context)  # repair 4.2: a missing-input answer's found files, as data
    carried_discovered_fields = set(carried_values)
    for field_name in input_fields:
        labeled = labelled_values.get(field_name)
        parsed = (
            confirmed_bindings.get(field_name)
            or corrected_bindings.get(field_name)
            or labeled
            or natural_bindings.get(field_name)
            or (
                content_bindings[field_name].path
                if field_name in content_bindings
                else None
            )
            or (
                cobra_expression
                if action == "run_cobra" and field_name == "expression_file"
                else cobra_design
                if action == "run_cobra" and field_name == "design_file"
                else None
            )
        )
        routed = getattr(decision, field_name, None)
        if parsed:
            setattr(decision, field_name, parsed)
            if (
                field_name not in carried_discovered_fields
                and (labeled or field_name in confirmed_bindings or field_name in corrected_bindings)
            ):
                explicit_input_values[field_name] = parsed
            if field_name in selections.resolved_fields or (
                field_name in (set(natural_bindings) | set(content_bindings))
                and not labeled
                and field_name not in confirmed_bindings
                and field_name not in corrected_bindings
            ):
                inferred_input_values.add(field_name)
        elif routed and (str(routed) in task or _stated(context, field_name, routed)
                         or named_in_folder(routed, selections.directory, task)):  # found_inputs (2026-11-29)
            explicit_input_values[field_name] = str(routed)
        elif routed:
            # Router-produced paths are untrusted unless the literal path appears
            # in the user's request. Otherwise the Planner would present a guessed
            # workspace file as "provided". A path the user stated in the
            # request this turn continues is the user's too (plan item 2): a
            # continuation's own text does not repeat it.
            setattr(decision, field_name, None)

    # M2 (a24b P21 "yeast_stress_logc.tsv", P16 "methylation_beta.csv and rnaseq_log.csv", P24): a file the request
    # names that no role hint matched was dropped, and toy data offered in its place. One named file for the one
    # unbound input -- or the two DRAGON layers in the order named -- is the user's; otherwise only the named files are
    # offered for the unbound inputs and the user says which role each plays (2026-11-04: "Run PANDA on
    # /data/counts.tsv" leaves three roles open, so it is asked, never guessed from the filename or the folder).
    # Preflight reports a named file that is not there.
    named_unbound = [path for path in _unbound_named(selections.named_paths, [getattr(decision, name) for name in input_fields])
                     if not _for_other_step(path, input_fields, task)]
    unbound_fields = [name for name in input_fields if not getattr(decision, name, None)]
    if named_unbound and len(named_unbound) == len(unbound_fields) and (
            len(unbound_fields) == 1 or set(unbound_fields) <= {"omics_layer_1", "omics_layer_2"}):
        for field_name, path in zip(sorted(unbound_fields), named_unbound):
            setattr(decision, field_name, path)
            explicit_input_values[field_name] = path
        named_unbound = []

    for field_name in evidence_fields:
        if field_name not in OUTPUT_ROLE_FIELDS:
            continue
        routed = getattr(decision, field_name, None)
        parsed = _task_path(task, field_name)
        if parsed:
            setattr(decision, field_name, parsed)
        elif routed and str(routed) not in task and not _stated(context, field_name, routed):
            setattr(decision, field_name, None)

    autonomous_values: dict[str, str] = {}
    autonomous_reasons: dict[str, str] = {}
    autonomous_sources: dict[str, str] = {}
    autonomous_bundle_ids: dict[str, str] = {}
    bundle_choices_by_field: dict[str, list[str]] = {}
    bundle_choice_ids: list[str] = []
    partial_bundle_selected = False
    for field_name in carried_discovered_fields:
        value = carried_values.get(field_name) or _task_path(task, field_name)
        if not value:
            continue
        setattr(decision, field_name, value)
        autonomous_values[field_name] = value
        autonomous_reasons[field_name] = (
            "Carried forward from the coherent bundle shown in the prior clarification."
        )
        autonomous_sources[field_name] = "discovered"
        autonomous_bundle_ids[field_name] = (
            f"directory:{_resolve_user_path(value).parent.resolve()}"
        )
    # A named file still unbound is asked for by role (see `_not_searched_reason`); neither a past run's inputs
    # nor a demo bundle may fill the roles it could be (2026-11-04).
    if profile_model.preferences.get("reuse_last_inputs") is True and not named_unbound:
        reused = reusable_episode_inputs(action, episode_models, context.policy)
        if reused and all(_offerable(value, search_root, demo_data) for value in reused[0].values()):
            reused_values, reason = reused
            for field_name, value in reused_values.items():
                if (
                    field_name not in protected_bindings
                    and field_name not in content_bindings
                    and field_name not in explicit_input_values
                ):
                    setattr(decision, field_name, value)
                    autonomous_values[field_name] = value
                    autonomous_reasons[field_name] = reason
                    autonomous_sources[field_name] = "discovered"
                    autonomous_bundle_ids[field_name] = f"reused:{reason}"
    if (
        _is_demo_request(task)
        and not _mentions_unspecified_data_directory(task)
        and profile_model.preferences.get("allow_demo_autofill", True) is not False
        and not explicit_input_values
        and not autonomous_values
        and not inferred_input_values
        and not protected_bindings
        and not named_unbound
    ):
        bundle = discover_demo_bundle(action)
        if bundle:
            bundle_values, reason = bundle
            for field_name, value in bundle_values.items():
                # A validated coherent bundle outranks ungrounded paths proposed by
                # the language-model router. Literal user paths were handled above.
                setattr(decision, field_name, value)
                autonomous_values[field_name] = value
                autonomous_reasons[field_name] = reason
                autonomous_sources[field_name] = "demo_bundle"
            if action == "run_bonobo":
                # The checked-in BONOBO toy fixture is intentionally already
                # log-transformed and centered; keep those declarations explicit
                # in the demo plan so preflight does not infer them for user data.
                decision.log_transformed = True
                decision.centered = True
    # Outputs are safe and reversible defaults; input datasets require evidence.
    nearby = search_root

    toy_bundles: list[str] = []
    if action in MULTI_FILE_ACTIONS and not autonomous_values and nearby is not None:
        discovery_anchors = {
            **explicit_input_values,
            **natural_bindings,
            **{
                field_name: assignment.path
                for field_name, assignment in content_bindings.items()
            },
        }
        found = discover_bundle_candidates(action, nearby, discovery_anchors)
        candidates = [item for item in found if all(_offerable(value, nearby, demo_data) for value in item.values.values())]
        bundles = [item for item in candidates if not item.missing_fields]
        if not bundles:  # what was withheld: complete toy sets, named in the reason (planning mode)
            toy_bundles = _toy_directories([next(iter(item.values.values())) for item in found
                                            if not item.missing_fields and item.values])
        bundle = bundles[0] if len(bundles) == 1 else None
        if bundle is not None:
            for field_name, value in bundle.values.items():
                if (
                    field_name in explicit_input_values
                    or field_name in natural_bindings
                    or field_name in content_bindings
                ):
                    continue
                setattr(decision, field_name, value)
                autonomous_values[field_name] = value
                autonomous_reasons[field_name] = bundle.reason
                autonomous_sources[field_name] = "discovered"
                autonomous_bundle_ids[field_name] = bundle.bundle_id
        elif len(bundles) > 1:
            bundle_choice_ids = [item.bundle_id for item in bundles]
            bundle_choices_by_field = {
                field_name: [
                    item.values[field_name]
                    for item in bundles
                    if item.values.get(field_name)
                ]
                for field_name in input_fields
            }
        elif candidates:
            most_complete = max(len(item.values) for item in candidates)
            best_partials = [
                item for item in candidates if len(item.values) == most_complete
            ]
            if len(best_partials) == 1:
                partial = best_partials[0]
                partial_bundle_selected = True
                for field_name, value in partial.values.items():
                    if (
                        field_name in explicit_input_values
                        or field_name in natural_bindings
                        or field_name in content_bindings
                    ):
                        continue
                    setattr(decision, field_name, value)
                    autonomous_values[field_name] = value
                    autonomous_reasons[field_name] = partial.reason
                    autonomous_sources[field_name] = "discovered"
                    autonomous_bundle_ids[field_name] = partial.bundle_id

    if (action == "normalize_expression" and not autonomous_values and nearby is not None
            and not getattr(decision, "expression_file", None) and not named_unbound
            and "expression_file" not in explicit_input_values | natural_bindings.keys() | content_bindings.keys()):
        # 2026-11-27: SNAIL, the first step of SNAIL -> LIONESS-PANDA -> PORCUPINE, found its matrix by file name only
        # ("expression"/"expr"), so data/porcupine-demo-ov/tcga_ov_40_raw_counts.tsv was never offered while the next
        # step's content check found the same folder. The matrix of a complete PANDA bundle whose genes validate
        # against its priors is offered here too; several such folders are a choice, never a pick.
        matrices = list(dict.fromkeys(
            item.values["expression_file"] for item in discover_bundle_candidates("run_panda", nearby, {})
            if not item.missing_fields and all(_offerable(value, nearby, demo_data) for value in item.values.values())))
        alone = False
        if not matrices and selections.directory is not None:
            # 2026-11-28: a named folder holding only the counts: its one raw-count matrix, found by content.
            from ..data.matrices import folder_matrices
            from ..presentation import _display_path

            matrices = [_display_path(path) for path in folder_matrices(Path(selections.directory), raw_counts=True)]
            alone = True
        if len(matrices) == 1:
            decision.expression_file = matrices[0]
            autonomous_values["expression_file"] = matrices[0]
            autonomous_reasons["expression_file"] = (
                f"The one raw-count matrix in the folder you named ({matrices[0]}), recognised by its contents."
                if alone else
                f"The expression matrix of the one complete input set found ({matrices[0]}): its genes match the "
                "motif and PPI priors in the same folder.")
            autonomous_sources["expression_file"] = "discovered"
            autonomous_bundle_ids["expression_file"] = f"directory:{Path(matrices[0]).parent}"
        elif matrices:
            bundle_choices_by_field = {"expression_file": matrices}


    if found_table := scorpion_cell_table(decision):  # networks per group need the cell table (2026-11-29)
        decision.cell_metadata_file, autonomous_reasons["cell_metadata_file"] = found_table
        autonomous_values["cell_metadata_file"] = decision.cell_metadata_file
        autonomous_sources["cell_metadata_file"] = "discovered"
        input_fields += [] if "cell_metadata_file" in input_fields else ["cell_metadata_file"]

    # A confirmed preference wins; otherwise a session owns its own folder
    # (session_outputs), and planning outside a session keeps outputs/demo.
    default_output_dir = str(
        profile_model.preferences.get("default_output_dir")
        or session_output_dir()
        or "outputs/demo"
    )
    evidence: list[InputEvidence] = []
    evidence_input_fields = [
        *input_fields,
        *[
            field_name
            for field_name in required
            if field_name in OUTPUT_ROLE_FIELDS
        ],
    ]
    for field_name in evidence_input_fields:
        value = getattr(decision, field_name) or _task_path(task, field_name)
        if value:
            setattr(decision, field_name, value)
            status = (
                autonomous_sources[field_name]
                if field_name in autonomous_values
                else "defaulted"
                if field_name in OUTPUT_ROLE_FIELDS and field_name in defaulted_fields
                else "selected"
                if field_name in selected_fields
                else "discovered"
                if field_name in inferred_input_values
                else "provided"
            )
            content_assignment = content_bindings.get(field_name)
            evidence.append(
                InputEvidence(
                    field=field_name,
                    status=status,
                    value=value,
                    reason=(
                        autonomous_reasons[field_name]
                        if field_name in autonomous_values
                        else (
                            (
                                "Role inferred from file contents by the LLM "
                                f"(confidence {content_assignment.confidence:.2f}). "
                                f"{content_assignment.rationale} Awaiting user confirmation."
                            )
                            if content_assignment is not None
                            else (
                                "Role inferred from the filename and awaiting content "
                                "compatibility confirmation."
                                if field_name in inferred_input_values
                                else "The project's default output location for this session."
                                if status == "defaulted"
                                else "Found by the agent; you confirmed it."
                                if status == "selected" and field_name in confirmed_bindings
                                else "Explicitly provided by the user or the intent parser."
                            )
                        )
                    ),
                    bundle_id=autonomous_bundle_ids.get(field_name),
                )
            )
            continue

        if field_name in {"output_file", "lioness_output"}:
            seed = decision.expression_file or decision.table_file or "expression.tsv"
            # Name the file after the method that writes it: a DRAGON or GIRAFFE
            # result used to default to `panda.tsv`.
            mode = next((name for name in ("puma", "panda", "dragon", "otter", "giraffe")
                         if name in action), "coexpression" if "lioness" in action else "panda")
            if action in ("normalize_expression", "reduce_dimensions"):  # named after its method, not "-panda"
                mode = decision.normalization_method or "normalized" if action == "normalize_expression" else decision.reduction_method or "pca"
                if action == "normalize_expression" and decision.log_transform:  # 2026-12-06: never over the unlogged one
                    mode += f"-{decision.log_transform}"
            if "lioness" in action:
                aggregate, sample_specific = _default_lioness_outputs(mode, seed, default_output_dir)
                value = aggregate if field_name == "output_file" else sample_specific
            else:
                value = _default_network_output(mode, seed, default_output_dir)
            setattr(decision, field_name, value)
            evidence.append(
                InputEvidence(
                    field=field_name,
                    status="defaulted",
                    value=value,
                    reason="The output location is reversible and does not overwrite an input, so the Planner used the project default.",
                )
            )
            continue
        if field_name == "output_dir" and action in {"run_condor", "run_cobra", "run_sambar", "run_bonobo",
                                                     "run_scorpion", "build_priors", "run_porcupine"}:
            # run_porcupine added 2026-11-28: a request's last step stopped to ask for a folder no other step asks for.
            value = f"{default_output_dir}/sponge_priors" if action == "build_priors" else default_output_dir
            decision.output_dir = value
            evidence.append(
                InputEvidence(
                    field=field_name,
                    status="defaulted",
                    value=value,
                    reason=f"The Planner used the default {action.removeprefix('run_').upper()} output directory.",
                )
            )
            continue

        keywords = _candidate_keywords(action, field_name)
        found_files = _find_candidate_files(keywords, nearby) if keywords and nearby else []
        candidates = [path for path in found_files if _offerable(path, nearby, demo_data)]
        toy_files = (_toy_directories(found_files)
                     if found_files and not candidates and action not in MULTI_FILE_ACTIONS else [])
        if nearby is None:
            # M2: the request named its own files or folders; only those are offered, never other data.
            candidates = list(named_unbound)
        if partial_bundle_selected:
            candidates = []
        if bundle_choices_by_field.get(field_name):
            candidates = bundle_choices_by_field[field_name]
        if nearby is None:
            selected = None
            reason = _not_searched_reason(selections, named_unbound, field_name)
        elif action in MULTI_FILE_ACTIONS:
            selected = None
            reason = (
                "Multiple complete validated input bundles are available; "
                "choose one before execution."
                if bundle_choices_by_field
                else toy_only_reason(toy_bundles) if toy_bundles
                else "I found no folder with a complete, valid set of the remaining "
                "inputs, so each one is asked for separately."
            )
        else:
            selected, reason = _choose_unambiguous_candidate(
                candidates,
                keywords,
                nearby,
            )
            if not selected and toy_files:
                reason = toy_only_reason(toy_files)
        if selected:
            setattr(decision, field_name, selected)
            evidence.append(
                InputEvidence(
                    field=field_name,
                    status="discovered",
                    value=selected,
                    reason=reason,
                    candidates=candidates[:5],
                )
            )
        else:
            evidence.append(
                InputEvidence(
                    field=field_name,
                    status="missing",
                    reason=reason,
                    candidates=candidates[:5],
                    candidate_bundle_ids=(
                        bundle_choice_ids[:5]
                        if bundle_choices_by_field.get(field_name)
                        else []
                    ),
                )
            )

    if action in {"run_dragon", "run_lioness_dragon"}:
        layer_items = [
            item for item in evidence
            if item.field in {"omics_layer_1", "omics_layer_2"}
        ]
        if any(item.status == "missing" for item in layer_items):
            # A single auto-discovered layer is not a usable DRAGON input pair.
            # Keep explicitly supplied paths visible, but ask for both when the
            # other half was only an ungrounded workspace discovery.
            for item in layer_items:
                if item.status in {"discovered", "demo_bundle"}:
                    item.status = "missing"
                    item.value = None
                    item.reason = (
                        f"{'LIONESS-DRAGON' if action == 'run_lioness_dragon' else 'DRAGON'} requires "
                        "both omics layers; this candidate was not selected without a complete "
                        "two-layer pair."
                    )
                    setattr(decision, item.field, None)

    if all(getattr(decision, field_name, None) for field_name in input_fields):
        context.preflight_errors[:] = list(dict.fromkeys(
            [*context.preflight_errors, *validate_workflow_inputs(action, decision)]
        ))
        if context.preflight_errors and not selections.issues:
            corrections = _role_corrections(
                action, decision, input_fields, context.content_mapper
            )
            if corrections and _apply_role_corrections(
                action, decision, corrections
            ):
                # The files were right and only their roles were crossed. The
                # corrected assignment now passes, so offer it for confirmation
                # instead of handing back an error the user has to translate.
                context.preflight_errors.clear()
                context.role_corrections.update(corrections)
                for field_name, value in corrections.items():
                    explicit_input_values.pop(field_name, None)
                    natural_bindings[field_name] = value
                    for item in evidence:
                        if item.field != field_name:
                            continue
                        item.value = value
                        item.status = "discovered"
                        item.reason = (
                            "Role read from the file contents after the filename "
                            "reading failed input validation. Awaiting user "
                            "confirmation."
                        )
            else:
                context.role_mismatch_hints[:] = _render_role_hints(
                    decision, corrections
                )
                context.gene_repair_hints[:] = _gene_repair_hints(
                    context.preflight_errors,
                    getattr(decision, "taxon", "") or "",
                    context.content_mapper,
                )
    context.preflight_errors.extend(selections.issues)
    handoff = context.workflow_handoff
    if (
        action == "run_bonobo"
        and handoff is not None
        and handoff.status == "validated"
        and not context.preflight_errors
        and decision.expression_file
        and decision.output_dir
    ):
        try:
            bundle = load_bonobo_inputs(
                decision.expression_file,
                decision.sample_names,
                genes_axis=decision.genes_axis,
                log_transformed=decision.log_transformed,
                centered=decision.centered,
            )
            paths = bonobo_artifact_paths(
                decision.output_dir,
                bundle.selected_sample_ids,
                decision.bonobo_output_format,
                save_pvals=decision.save_pvals,
            )
            artifact_paths = {
                "coexpression_network": [str(path) for path in paths["networks"]],
            }
            if decision.save_pvals:
                artifact_paths["pvalue_matrix"] = [
                    str(path) for path in paths["pvalues"]
                ]
            context.workflow_handoff = handoff.model_copy(
                update={
                    "sample_ids": list(bundle.selected_sample_ids),
                    "gene_ids": list(bundle.gene_ids),
                    "source_artifact_paths": artifact_paths["coexpression_network"],
                    "artifact_paths": artifact_paths,
                }
            )
        except (OSError, TypeError, ValueError) as error:
            context.preflight_errors.append(
                f"BONOBO handoff identity could not be validated: {error}"
            )
    from ..dimred_request import metadata_file_evidence  # colouring by a column without the table (2026-12-06)

    evidence.extend(metadata_file_evidence(decision))
    return evidence


def _role_corrections(
    action: str,
    decision: Any,
    input_fields: list[str],
    mapper: Any | None,
) -> dict[str, str]:
    """Read the supplied files by content when validation has already failed.

    Only reached once validation failed, so the extra content read is never on
    the path of a run that is going to succeed.
    """
    bindings = {
        field_name: str(getattr(decision, field_name, None) or "")
        for field_name in input_fields
        if getattr(decision, field_name, None)
    }
    return detect_role_mismatches(action, bindings, mapper)


def _apply_role_corrections(
    action: str,
    decision: Any,
    corrections: dict[str, str],
) -> bool:
    """Try the corrected assignment, and keep it only if it actually validates.

    Reporting a crossed pair without acting on it leaves the user to retype
    paths the agent already worked out. Acting on it without revalidating would
    trade one wrong assignment for another, so the correction has to earn its
    place: it is kept only when the workflow's own validator accepts it, and it
    still reaches the user as a confirmation rather than as a decision.
    """
    previous = {
        field_name: getattr(decision, field_name, None) for field_name in corrections
    }
    for field_name, value in corrections.items():
        setattr(decision, field_name, value)
    if not validate_workflow_inputs(action, decision):
        return True
    for field_name, value in previous.items():
        setattr(decision, field_name, value)
    return False


def _render_role_hints(decision: Any, corrections: dict[str, str]) -> list[str]:
    """Report a crossed pair the corrected assignment could not resolve."""
    return [
        f"{field_name}: {_resolve_user_path(str(getattr(decision, field_name, '')))}"
        f" does not match this role; {path} does"
        for field_name, path in sorted(corrections.items())
    ]


def _unrecognized_labels(errors: list[str]) -> list[str]:
    """Read back the labels the authority rejected, from the shared phrase."""
    labels: list[str] = []
    for error in errors:
        _, separator, listed = error.partition(UNRECOGNIZED_PHRASE)
        if not separator:
            continue
        listed = re.sub(
            r"\s+\(and \d+ more; see detailed input inspection\)\s*$",
            "",
            listed,
        )
        labels.extend(value.strip() for value in listed.split(",") if value.strip())
    return list(dict.fromkeys(labels))


def _gene_repair_hints(
    preflight_errors: list[str],
    taxon: str,
    mapper: Any | None,
) -> list[str]:
    """Explain what a rejected label was probably meant to be.

    Advisory only, and only on a path that has already failed. A proposed
    symbol appears solely when the gene authority confirms it exists.
    """
    labels = _unrecognized_labels(preflight_errors)
    if not labels:
        return []
    return [
        (
            f"{label}: probably {symbol}. {reason}".strip()
            if symbol
            else f"{label}: {reason}"
        )
        for label, symbol, reason in suggest_gene_corrections(labels, taxon, mapper)
    ]
