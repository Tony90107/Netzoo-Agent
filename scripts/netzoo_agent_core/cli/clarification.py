"""Clarification and preference-confirmation interaction."""

from __future__ import annotations

import re
from pathlib import Path

from workflow_registry import ACTION_DEFINITIONS, registered_actions_for_family

from ..contracts import (
    ClarificationInputError,
    InputConfirmation,
    InputEvidence,
    LIONESS_MODE_QUESTION,
    TaskDecision,
    WorkflowPlan,
    _is_demo_request,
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
    "bundle_clarification_continuation",
    "resolve_clarification",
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


def _action_for_registered_choice(value: str) -> str | None:
    normalized = value.casefold()
    for action in registered_actions_for_family("lioness"):
        definition = ACTION_DEFINITIONS[action]
        if definition.workflow.casefold() in normalized or action.casefold() in normalized:
            return action
    return None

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
    decision = TaskDecision.model_validate(plan.decision)
    if decision.action == "download_string":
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
    if decision.action == "normalize_expression":
        return _normalization_continuation(decision, assignments)
    carried = [
        item
        for item in plan.evidence
        if item.status == "discovered" and item.value and item.field not in assignments
    ]
    # The files the user already gave stay given: a continuation is a new text, and without them "Run PORCUPINE on
    # <network> with <gmt>" asked for both again once the output folder was answered (live 2026-11-09 b6).
    kept = [
        item
        for item in plan.evidence
        if item.status in {"provided", "selected"} and item.value and item.field not in assignments
    ]
    selected_fields = [
        *[f"{item.field} is {item.value}" for item in (*kept, *carried)],
        *[f"{field_name} is {value}" for field_name, value in assignments.items()],
    ]
    selected_markers = " ".join(
        f"SELECTED_FIELD={field_name}." for field_name in assignments
    )
    carried_markers = " ".join(
        f"CARRIED_DISCOVERED_FIELD={item.field}." for item in carried
    )
    continuation = (
        f"PREVIOUS_ACTION={decision.action}. Continue the previous {plan.workflow} task; "
        "do not treat this as a new task. "
        "Selected input: " + "; ".join(selected_fields) + ". "
        f"{selected_markers} {carried_markers}".rstrip()
    )
    if plan.workflow_handoff is not None:
        handoff = plan.workflow_handoff
        continuation += (
            f" Preserve the validated {handoff.producer_workflow} downstream handoff to "
            f"{handoff.consumer_workflow or 'the registered consumer'} "
            "with the same sample IDs and gene order."
        )
    return continuation

def _normalization_continuation(decision: TaskDecision, assignments: dict[str, str]) -> str:
    """The normalization request again, with the chosen method and every file it already had, as assignments."""
    method = (assignments.get("normalization_method") or decision.normalization_method or "").strip().lower()
    candidates = decision.normalization_choice.candidates if decision.normalization_choice else []
    if method not in (candidates or ["snail", "rle", "tmm", "quantile", "fpkm"]):
        raise ClarificationInputError("Choose one of: " + ", ".join(candidates or ["snail", "rle", "tmm", "quantile", "fpkm"]) + ".")
    parts = [f"PREVIOUS_ACTION=normalize_expression. Normalize the expression matrix; normalization_method={method}"]
    for field_name in ("expression_file", "groups_file", "gene_lengths_file", "output_file"):
        if value := assignments.get(field_name) or getattr(decision, field_name, None):
            parts.append(f"{field_name}={value}")
    parts += [f"then run {ACTION_DEFINITIONS[action].workflow} on it" for action in _later_steps(decision)]
    return "; ".join(parts) + "." + _settings_text(decision)


def _later_steps(decision: TaskDecision) -> list[str]:
    """The steps the plan carries after this one: its then_action, then later_actions (2026-11-28)."""
    return list(dict.fromkeys([*([decision.then_action] if decision.then_action else []), *decision.later_actions]))


def _settings_text(decision: TaskDecision) -> str:
    """The run settings the plan already holds, as assignments a continuation carries ("PORCUPINE.n_cores=8;"): this
    step's own and the ones the request gave its later steps (2026-11-28: the approved confirmation once dropped
    them, and PORCUPINE ran with its defaults)."""
    from ..lean.stated_settings import as_assignments

    workflow = ACTION_DEFINITIONS[decision.action].workflow if decision.action in ACTION_DEFINITIONS else None
    def word(value):
        return ",".join(map(str, value)) if isinstance(value, list) else value

    # 2026-11-29 (live): text settings too -- SCORPION's group_by=sample was lost after "y", and one network was built
    # from all cells instead of one per sample.
    own = {f"{workflow}.{control.name}": word(getattr(decision, control.name, None))
           for control in (ACTION_DEFINITIONS[decision.action].controls if workflow else ())
           if control.control_type in ("integer", "number", "boolean", "enum", "string", "string_list")}
    step = f" CHAIN_STEP={decision.chain_step};" if decision.chain_step else ""
    return as_assignments({**own, **decision.chain_settings}) + step


def bundle_clarification_continuation(plan: WorkflowPlan, answer: str) -> str:
    """Apply one complete typed bundle atomically to the pending workflow."""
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
    return (
        clarification_continuation(plan, option.inputs)
        + f" SELECTED_BUNDLE_ID={option.bundle_id}."
    )

def resolve_clarification(plan: WorkflowPlan, answer: str) -> str:
    """Convert paths or candidate numbers into a canonical continuation request."""
    missing = [item for item in plan.evidence if item.status == "missing"]
    mode_evidence = next(
        (item for item in missing if item.field == "lioness_mode"),
        None,
    )
    if mode_evidence is not None:
        stripped = answer.strip().strip("'\"")
        selected = _candidate_selection(mode_evidence, stripped)
        selected_action = _action_for_registered_choice(selected)
        if selected_action is None:
            return (
                "Continue the previous LIONESS task. The LIONESS base method is still "
                f"unresolved because the user answered: {answer}. Ask them to choose "
                "one of the registered LIONESS-compatible workflow options."
            )
        workflow_name = ACTION_DEFINITIONS[selected_action].workflow
        decision = TaskDecision.model_validate(plan.decision)
        known_fields = []
        for field_name in (
            "expression_file",
            "motif_file",
            "ppi_file",
            "mirna_file",
            "output_file",
            "lioness_output",
        ):
            value = getattr(decision, field_name, None)
            if value:
                known_fields.append(f"{field_name} is {value}")
        demo_instruction = " as a demo/test" if _is_demo_request(plan.objective) else ""
        continuation = (
            f"PREVIOUS_ACTION={selected_action}. Continue the previous LIONESS task; "
            f"run {workflow_name}{demo_instruction}. "
            "Do not treat this mode selection as a new conceptual question."
        )
        if known_fields:
            continuation += " Confirmed inputs: " + "; ".join(known_fields) + "."
        return continuation

    unresolved = [item for item in missing if item.field != "lioness_mode"]
    if len(unresolved) != 1:
        raise ClarificationInputError(
            "Please answer the current missing input in the interactive wizard."
        )
    assignments = parse_clarification_assignments(
        plan,
        answer,
        target_field=unresolved[0].field,
    )
    return clarification_continuation(plan, assignments)

def _render_clarification_prompt(
    plan: WorkflowPlan,
    selected: dict[str, str] | None = None,
    *,
    custom: bool = False,
) -> str:
    mode_evidence = next(
        (
            item
            for item in plan.evidence
            if item.status == "missing" and item.field == "lioness_mode"
        ),
        None,
    )
    if mode_evidence is not None:
        lines = [_ui_text(LIONESS_MODE_QUESTION)]
        for index, candidate in enumerate(mode_evidence.candidates, 1):
            lines.append(f"{index}. {candidate}")
        lines.append(_ui_text("Selection > "))
        return "\n".join(lines)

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
