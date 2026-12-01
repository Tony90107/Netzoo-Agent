"""Clarification and preference-confirmation interaction."""

from __future__ import annotations

import re
from pathlib import Path

from workflow_registry import ACTION_DEFINITIONS

from ..contracts import (
    ClarificationInputError,
    InputConfirmation,
    InputEvidence,
    TaskDecision,
    WorkflowPlan,
    _ui_text,
)
from ..interpretation import INPUT_LABELS
from ..interpretation.request_parameters import extract_explicit_taxon
from ..presentation import _ui_text_quoting


_FIELD_ASSIGNMENT = re.compile(
    r"(?:^|[\s,;])(?:"
    + "|".join(re.escape(field_name) for field_name in INPUT_LABELS)
    + r")\s*=",
    flags=re.IGNORECASE,
)

__all__ = [
    "_candidate_selection",
    "parse_clarification_assignments",
    "clarification_continuation",
    "bundle_assignments",
    "input_choice",
    "clarification_prompt",
    "custom_clarification_prompt",
    "preference_confirmation_prompt",
    "preference_continuation",
    "input_confirmation_prompt",
    "input_confirmation",
]

_NOT_A_PATH = frozenset({"y", "yes", "n", "no", "ok", "okay"})


def _candidate_selection(evidence: InputEvidence, value: str) -> str:
    cleaned = value.strip("'\".。")
    if cleaned.casefold() in _NOT_A_PATH and evidence.field.endswith(("_file", "_dir", "_output")):
        # "y" was taken as PORCUPINE's output folder (live 2026-11-09 a6): a yes or no never names a file.
        raise ClarificationInputError(f"{evidence.field} needs a path or a candidate number, not {cleaned!r}.")
    if not cleaned.isdigit():
        return cleaned
    index = int(cleaned) - 1
    if evidence.candidates and 0 <= index < len(evidence.candidates):
        return evidence.candidates[index]
    raise ClarificationInputError(
        f"{evidence.field} has no candidate numbered {cleaned}."
    )

def _plan_user_data(plan: WorkflowPlan) -> list[str]:
    """The paths, file names and folders a plan's question can quote."""
    values = [option.directory for option in plan.input_bundle_options]
    for item in plan.evidence:
        if item.value:
            values.extend((item.value, Path(item.value).name, str(Path(item.value).parent)))
    return values


def parse_clarification_assignments(
    plan: WorkflowPlan,
    answer: str,
    *,
    selected: dict[str, str] | None = None,
    target_field: str,
) -> dict[str, str]:
    """Parse one wizard response for its current missing field."""
    missing = [item for item in plan.evidence if item.status == "missing"]
    evidence_by_field = {item.field: item for item in missing}
    assignments = dict(selected or {})
    if target_field not in evidence_by_field:
        raise ClarificationInputError(
            "The current missing input could not be resolved."
        )
    stripped = answer.strip().strip("'\"")
    if stripped:
        if _FIELD_ASSIGNMENT.search(stripped):
            input_label = INPUT_LABELS.get(target_field, target_field)
            raise ClarificationInputError(
                f"Enter a candidate number or the full path for {input_label}; "
                "do not use field=value syntax."
            )
        assignments[target_field] = _candidate_selection(
            evidence_by_field[target_field],
            stripped,
        )
    return assignments

def clarification_continuation(
    plan: WorkflowPlan,
    assignments: dict[str, str],
) -> str:
    """The STRING download's answered species and network type as its continuation text, which the older routing
    reads (STRING is outside the six packages). Every other plan's answers are typed (`input_choice`,
    `input_confirmation`; architecture repair 4.2), so their text continuation -- PREVIOUS_ACTION, SELECTED_FIELD,
    CARRIED_DISCOVERED_FIELD -- went with stage 2 (2026-11-30)."""
    decision = TaskDecision.model_validate(plan.decision)
    if decision.action != "download_string":
        raise ValueError(f"{decision.action} answers are typed (input_choice), not continuation text")
    species = assignments.get("taxon") or decision.taxon
    kind = assignments.get("string_network_type") or decision.string_network_type
    if not species or not kind:
        raise ClarificationInputError("Provide both a species and a STRING network type.")
    if kind not in {"functional", "physical", "regulatory"}:
        raise ClarificationInputError("Choose functional, physical, or regulatory.")
    return (
        "PREVIOUS_ACTION=download_string. Download the existing STRING network; "
        f"taxon={species}; string_network_type={kind}; "
        f"output_dir={decision.output_dir or 'data/string'}."
    )


def bundle_assignments(plan: WorkflowPlan, answer: str) -> dict[str, str]:
    """The files of the complete bundle the answer picks (by number, folder or id)."""
    return dict(_bundle_option(plan, answer)[0])


def _bundle_option(plan: WorkflowPlan, answer: str) -> tuple[dict[str, str], str]:
    cleaned = answer.strip().strip("'\".。")
    option = None
    if cleaned.isdigit():
        index = int(cleaned) - 1
        if 0 <= index < len(plan.input_bundle_options):
            option = plan.input_bundle_options[index]
    else:
        option = next(
            (
                item
                for item in plan.input_bundle_options
                if cleaned == item.directory or cleaned == item.bundle_id
            ),
            None,
        )
    if option is None:
        raise ClarificationInputError(
            f"The current plan has no complete bundle numbered {cleaned}."
        )
    missing_from_option = [
        field_name
        for field_name in plan.missing_inputs
        if field_name not in option.inputs
    ]
    if missing_from_option:
        raise ClarificationInputError(
            "The selected bundle is incomplete for: " + ", ".join(missing_from_option)
        )
    return dict(option.inputs), option.bundle_id


def _render_clarification_prompt(
    plan: WorkflowPlan,
    selected: dict[str, str] | None = None,
    *,
    custom: bool = False,
) -> str:
    if plan.input_bundle_options and not custom:
        lines = [
            _ui_text(
                "Choose one complete input bundle, or enter custom to select files "
                "individually."
            )
        ]
        for index, option in enumerate(plan.input_bundle_options, 1):
            lines.append(f"{index}. {option.directory}/")
            lines.extend(
                f"   - {Path(value).name}" for value in option.inputs.values()
            )
        lines.append(_ui_text("Bundle selection > "))
        return "\n".join(lines)

    selected = selected or {}
    all_missing_items = [item for item in plan.evidence if item.status == "missing"]
    missing_items = [item for item in all_missing_items if item.field not in selected]
    if not missing_items:
        # A preflight failure can make the plan non-ready without creating a
        # missing evidence item: all paths are present, but one or more files
        # are malformed or identifier-incompatible. Preserve that actionable
        # diagnostic instead of reporting that no input is required.
        if plan.status == "needs_input" and plan.question:
            return plan.question + "\n\n" + input_confirmation_prompt(
                plan,
                correction=True,
            )
        return _ui_text("No additional input is required.")

    current = missing_items[0]
    completed = len(all_missing_items) - len(missing_items)
    input_label = workflow_input_label(current.field, TaskDecision.model_validate(plan.decision).action)
    input_label = input_label[:1].upper() + input_label[1:]
    lines = []
    if custom:
        lines.extend(
            [
                _ui_text(
                    "Custom input composition: files may come from different bundles. "
                    "Compatibility validation is required before execution."
                ),
                "",
            ]
        )
    if not custom and not selected and plan.question:
        # The question quotes the plan's own discovered folder and file names,
        # which may be in any language (Log 192).
        lines.extend([_ui_text_quoting(plan.question, _plan_user_data(plan)), ""])
    if current.field == "normalization_method":
        lines.append(current.reason)
        lines.extend(f"{index}. {candidate}" for index, candidate in enumerate(current.candidates, 1))
        lines.append(_ui_text("Choose a method (number or name) > "))
        return "\n".join(lines)
    if TaskDecision.model_validate(plan.decision).action == "download_string":
        lines.append("Species name or NCBI taxonomy ID > " if current.field == "taxon"
                     else "Choose functional, physical, or regulatory (or 1–3) > ")
        if current.candidates:
            lines.extend(f"{index}. {candidate}" for index, candidate in enumerate(current.candidates, 1))
        return "\n".join(lines)
    lines.extend(
        [
            _ui_text(
                f"Select input {completed + 1} of {len(all_missing_items)}: "
                f"{input_label} ({current.field})"
            ),
            _ui_text("Enter a candidate number or a full path."),
        ]
    )
    if selected:
        lines.append(_ui_text("Selections so far:"))
        for field_name, value in selected.items():
            lines.append(f"- {field_name}: {value}")
    if current.candidates:
        for candidate_index, candidate in enumerate(current.candidates, 1):
            lines.append(f"{candidate_index}. {candidate}")
    else:
        from ..planning.evidence import NOT_SEARCHED

        if (current.reason or "").startswith(NOT_SEARCHED):
            lines.append(current.reason)  # M2 (live m2a P33): why no other data was offered
        lines.append(_ui_text("Enter the full path."))
    lines.append(_ui_text("Selection > "))
    return "\n".join(lines)

def clarification_prompt(
    plan: WorkflowPlan,
    selected: dict[str, str] | None = None,
) -> str:
    """Render ordinary or complete-bundle clarification."""
    return _render_clarification_prompt(plan, selected, custom=False)

def custom_clarification_prompt(
    plan: WorkflowPlan,
    selected: dict[str, str] | None = None,
) -> str:
    """Render the explicitly requested per-field composition wizard."""
    return _render_clarification_prompt(plan, selected, custom=True)

def preference_confirmation_prompt(plan: WorkflowPlan) -> str:
    lines = [_ui_text("Save these long-term preferences? [y/N]")]
    for proposal in plan.preference_proposals:
        lines.append(f"- {proposal.key} = {proposal.value}")
    lines.append(_ui_text("Confirmation > "))
    return "\n".join(lines)

def preference_continuation(plan: WorkflowPlan, approved: bool) -> str:
    marker = (
        "PREFERENCE_CONFIRMATION_APPROVED"
        if approved
        else "PREFERENCE_CONFIRMATION_REJECTED"
    )
    decision = TaskDecision.model_validate(plan.decision)
    return (
        f"{marker}. Continue the previous {plan.workflow} task with action "
        f"{decision.action}. Do not propose these preference updates again in this turn."
    )


def workflow_input_label(field: str, action: str | None) -> str:
    """The input's label in the active workflow's words: an output folder is named after the workflow that writes it
    (2026-11-06: PORCUPINE's was shown as "CONDOR output directory")."""
    if field == "output_dir" and action in ACTION_DEFINITIONS:
        return _ui_text(f"{ACTION_DEFINITIONS[action].workflow} output directory")
    return INPUT_LABELS.get(field, field)


def input_confirmation_prompt(plan: WorkflowPlan, *, correction: bool = False) -> str:
    """Render the common local-input confirmation, independent of workflow name."""
    if correction:
        return (
            "Please provide corrected paths as field=path assignments "
            "(for example expression_file=data/expression.tsv). "
            "The files will be inspected again before execution.\n"
            "Correction > "
        )
    return (
        (plan.question or "Are these local inputs the files you want to use? [y/N]")
        + "\n\n> "
    )


def input_confirmation(plan: WorkflowPlan, answer: str, *, approved: bool) -> InputConfirmation:
    """The user's yes or corrected paths for the files a plan showed, as data (architecture repair phase 3).

    The plan's own decision is carried as it is -- its workflow, the steps it chains, their settings, the organism and
    the outputs -- so nothing is re-read from words; the files carry their provenance. A correction may also give
    the organism (a preflight that cannot check gene symbols without one asks for it): `taxon=human`,
    `species=Homo sapiens` and the Chinese forms are read by the same reader the rest of the system uses.
    """
    decision = TaskDecision.model_validate(plan.decision)
    outputs = {"output_file", "lioness_output", "output_dir"}
    provided = {item.field: str(item.value) for item in plan.evidence if item.value and item.status == "provided"}
    if approved:
        shown = [item for item in plan.evidence if item.value and item.field not in outputs]
        return InputConfirmation(
            approved=True, decision=decision.model_dump(),
            inputs={item.field: str(item.value) for item in shown},
            # a file the agent found and the user approved is the user's choice ("you chose it"), not a path they gave
            selected=[item.field for item in shown if item.status != "provided"],
            defaulted=[item.field for item in plan.evidence
                       if item.value and item.field in outputs and item.status == "defaulted"],
            provided=provided)
    answered_taxon = extract_explicit_taxon(answer)
    allowed = {item.field for item in plan.evidence if item.field not in outputs}
    corrected = {field_name: value.strip("'\".。")
                 for field_name, value in re.findall(r"([a-z_]+)\s*=\s*([^\s,;]+)", answer, flags=re.IGNORECASE)
                 if field_name in allowed}
    if not corrected and not answered_taxon:
        raise ClarificationInputError("Provide a corrected input as field=path, or the organism as taxon=human.")
    if answered_taxon:
        decision = decision.model_copy(update={"taxon": answered_taxon})
    return InputConfirmation(approved=False, decision=decision.model_dump(), inputs=corrected,
                             provided={name: value for name, value in provided.items() if name not in corrected})


def input_choice(plan: WorkflowPlan, assignments: dict[str, str]) -> InputConfirmation:
    """What the user chose for the inputs a plan still missed -- candidate numbers, paths or a complete bundle -- as
    data (architecture repair 4.2, 2026-11-30). Before, it became "PREVIOUS_ACTION=... Selected input: f is v.
    SELECTED_FIELD=f. CARRIED_DISCOVERED_FIELD=g.", which sent the turn to the older routing path (a model call) and
    had the planner re-read the files from the words. Now the plan's own decision carries on: the chosen files are
    the user's, the ones they gave before stay theirs, and the ones the agent found are still to be confirmed.
    """
    from ..settings import INPUT_ROLE_FIELDS, OUTPUT_ROLE_FIELDS

    decision = TaskDecision.model_validate(plan.decision)
    if "normalization_method" in assignments:  # a normalization's method question (the choice it offered)
        method = assignments["normalization_method"].strip().lower()
        allowed = (decision.normalization_choice.candidates if decision.normalization_choice else []) or [
            "snail", "rle", "tmm", "quantile", "fpkm"]
        if method not in allowed:
            raise ClarificationInputError("Choose one of: " + ", ".join(allowed) + ".")
        assignments = {**assignments, "normalization_method": method}
    chosen = {name: value for name, value in assignments.items() if name in INPUT_ROLE_FIELDS}
    settings = {name: value for name, value in assignments.items()
                if name not in INPUT_ROLE_FIELDS and name in TaskDecision.model_fields}
    if settings:
        decision = TaskDecision.model_validate({**decision.model_dump(), **settings})
    others = [item for item in plan.evidence if item.value and item.field not in assignments]
    kept = [item for item in others if item.field in INPUT_ROLE_FIELDS and item.status in {"provided", "selected"}]
    return InputConfirmation(
        approved=True, decision=decision.model_dump(),
        inputs={**{item.field: str(item.value) for item in kept}, **chosen},
        selected=[*chosen, *(item.field for item in kept if item.status == "selected")],
        provided={**{item.field: str(item.value) for item in others if item.status == "provided"},
                  **{name: value for name, value in settings.items() if name in OUTPUT_ROLE_FIELDS}},
        carried={item.field: str(item.value) for item in others
                 if item.field in INPUT_ROLE_FIELDS and item.status == "discovered"})
