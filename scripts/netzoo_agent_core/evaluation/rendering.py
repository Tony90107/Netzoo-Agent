"""User-facing rendering for plan reviews and execution outcomes."""

from __future__ import annotations

import re

from ..contracts import (
    EvaluationResult,
    PlanEvaluationResult,
    ToolExecutionResult,
    VERBOSE_OUTPUT,
    WorkflowPlan,
    _ui_text,
)
from ..outcomes import effective_results, terminal_failed
from ..data.paths import _resolve_user_path
from workflow_registry import workflow_name
from ..data.normalization import LOG_TRANSFORMS, METHOD_LABELS, default_snail_reason, raw_counts_line
from ..prior_request import sponge_plan_lines

def render_plan_evaluation(evaluation: PlanEvaluationResult) -> str:
    """Render the typed rubric as Markdown for audit; code never parses this table."""

    def cell(value: str) -> str:
        return value.replace("|", "\\|").replace("\n", " ")

    lines = [
        "| Criterion | Required | Result | Detail |",
        "|---|---:|---|---|",
    ]
    for item in evaluation.rubric:
        lines.append(
            f"| {cell(item.criterion)} | {'yes' if item.required else 'no'} | "
            f"{item.result} | {cell(item.detail)} |"
        )
    lines.extend(
        [
            "",
            f"Plan evaluation: **{evaluation.status}** ({evaluation.score}/100).",
            evaluation.summary,
        ]
    )
    return "\n".join(lines)


def render_plan_rejection_response(evaluation: PlanEvaluationResult) -> str:
    return (
        "No tool was executed because the pre-execution Plan Evaluator rejected "
        "the plan.\n\n" + render_plan_evaluation(evaluation)
    )


def render_verbose_execution_response(
    plan: WorkflowPlan,
    results: list[ToolExecutionResult],
    evaluation: EvaluationResult | None,
) -> str:
    """Render the full auditable execution report used by --verbose."""
    results = effective_results(results)
    has_failure = terminal_failed(results, evaluation)
    has_dry_run = any(item.status == "dry_run" for item in results)
    if has_failure:
        headline = "The workflow stopped because the Evaluator detected a validation or execution failure."
    elif has_dry_run:
        headline = "The command preview completed. This was a dry run; the analysis tool was not executed."
    else:
        headline = "The workflow completed, and the output artifacts passed the Executor existence checks."

    lines = [headline, "", f"Workflow: {plan.workflow}", "", "Step results:"]
    for index, item in enumerate(results, 1):
        marker = (
            "✓"
            if item.status == "success"
            else "◌"
            if item.status == "dry_run"
            else "✗"
        )
        lines.append(f"{index}. {marker} {item.action} — {item.status}")
        if item.metrics:
            useful_metrics = {
                key: value
                for key, value in item.metrics.items()
                if key not in {"raw_output_chars", "raw_output_truncated"}
            }
            if useful_metrics:
                lines.append(
                    "   metrics: "
                    + ", ".join(
                        f"{key}={value}" for key, value in useful_metrics.items()
                    )
                )
        for warning in item.warnings:
            lines.append(f"   warning: {warning}")
        for error in item.errors:
            lines.append(f"   error: {error}")
        if item.log_file:
            lines.append(f"   log: {item.log_file}")

    artifacts = []
    for item in results:
        if item.status != "success":
            continue
        for artifact in item.artifacts:
            if artifact not in artifacts:
                artifacts.append(artifact)
    if artifacts:
        lines.extend(["", "Output artifacts:"])
        for artifact in artifacts:
            path = _resolve_user_path(artifact)
            if path.is_file():
                lines.append(f"- {artifact} ({path.stat().st_size} bytes)")
            elif path.is_dir():
                lines.append(f"- {artifact}/ (directory)")
            else:
                lines.append(f"- {artifact} (not created)")

    inspection_results = [
        item
        for item in results
        if item.action.startswith("inspect_") and item.raw_output
    ]
    if inspection_results:
        lines.extend(["", "Validation summary:", inspection_results[-1].raw_output])
    if evaluation:
        lines.extend(["", f"Evaluator: {evaluation.status} — {evaluation.reason}"])
    return "\n".join(lines)


def _compact_field_label(field_name: str) -> str:
    return {
        "expression_file": "Expression",
        "motif_file": "Motif/prior",
        "ppi_file": "PPI",
        "mirna_file": "miRNA list",
        "coexpression_file": "Adjusted co-expression",
        "network_file": "Network",
        "output_file": "Aggregate/network output",
        "lioness_output": "Sample-specific output",
        "output_dir": "Output directory",
    }.get(field_name, field_name.replace("_", " ").capitalize())


def _extract_command_preview(results: list[ToolExecutionResult]) -> str | None:
    for item in reversed(results):
        fenced = re.search(r"```bash\s*\n([^\n]+)", item.raw_output)
        if fenced:
            return fenced.group(1).strip()
        executed = re.search(r"^Command:\s*`([^`]+)`", item.raw_output, re.MULTILINE)
        if executed:
            return executed.group(1).strip()
    return None


def _compact_validation_highlights(results: list[ToolExecutionResult]) -> list[str]:
    inspection = next(
        (
            item
            for item in reversed(results)
            if item.action.startswith("inspect_") and item.status == "success"
        ),
        None,
    )
    if not inspection:
        return []
    highlights = []
    expression_section = re.search(
        r"- expression:.*?(?=\n- |\Z)",
        inspection.raw_output,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if expression_section:
        section = expression_section.group(0)
        data_shape = re.search(
            r"^\s*data shape:\s*([^\n]+)", section, flags=re.IGNORECASE | re.MULTILINE
        )
        raw_shape = re.search(
            r"^\s*shape:\s*([^\n]+)", section, flags=re.IGNORECASE | re.MULTILINE
        )
        if data_shape:
            highlights.append(
                f"Expression shape: {data_shape.group(1).strip().replace(' x ', ' × ')}"
            )
            if raw_shape:
                highlights.append(
                    f"Raw table shape: {raw_shape.group(1).strip().replace(' x ', ' × ')}"
                )
        elif raw_shape:
            # Backward-compatible fallback for older tool reports that did not
            # expose the normalized biological shape yet.
            highlights.append(f"Expression shape: {raw_shape.group(1).strip()}")
    labels = {
        "motif target genes overlapping expression genes": "Motif targets ↔ expression genes",
        "motif tfs overlapping ppi tfs": "Motif TFs ↔ PPI TFs",
        "mirna names overlapping motif/prior regulators": "miRNAs ↔ motif/prior regulators",
    }
    for raw_line in inspection.raw_output.splitlines():
        line = raw_line.strip().removeprefix("- ")
        lowered = line.casefold()
        for prefix, label in labels.items():
            if lowered.startswith(prefix + ":"):
                highlights.append(f"{label}: {line.split(':', 1)[1].strip()}")
                break
    return highlights[:4]


def render_compact_execution_response(
    plan: WorkflowPlan,
    results: list[ToolExecutionResult],
    evaluation: EvaluationResult | None,
) -> str:
    """Render the default user-facing result with progressive disclosure."""
    results = effective_results(results)
    has_failure = terminal_failed(results, evaluation)
    has_dry_run = any(item.status == "dry_run" for item in results)
    status = "FAILED" if has_failure else "DRY RUN" if has_dry_run else "COMPLETED"
    lines = [f"{plan.workflow} · {status}"]

    input_evidence = [
        item
        for item in plan.evidence
        if item.value
        and item.field not in {"output_file", "lioness_output", "output_dir"}
    ]
    if input_evidence:
        lines.extend(["", "Inputs"])
        for item in input_evidence:
            source = {
                "provided": "provided",
                "selected": "selected",
                "discovered": "auto-discovered",
                "derived": "derived input",
                "demo_bundle": "demo bundle",
                "defaulted": "default",
            }.get(item.status, item.status)
            method = (plan.decision or {}).get("normalization_method") or "snail"
            unused = plan.workflow == "NORMALIZE-EXPRESSION" and (
                (item.field == "groups_file" and method != "snail" and not (plan.decision or {}).get("batch_file"))
                or (item.field == "gene_lengths_file" and method != "fpkm"))
            lines.append(
                f"- {_compact_field_label(item.field)}: {item.value} [{source}]"
                + (f" -- not used: only {'SNAIL' if item.field == 'groups_file' else 'FPKM'} reads it" if unused else "")
            )
        if (plan.workflow == "NORMALIZE-EXPRESSION" and (plan.decision or {}).get("normalization_method") == "snail"
                and not any(item.field == "groups_file" for item in input_evidence)):
            lines.append(
                "- Groups file: not given -- all samples form one group, so SNAIL gives a quantile normalization; "
                "give a sample-to-group file (tissue or condition) for group-aware normalization."
            )
        if plan.workflow == "NORMALIZE-EXPRESSION" and (chosen := (plan.decision or {}).get("normalization_method")):
            choice = (plan.decision or {}).get("normalization_choice") or {}
            quotes = ", ".join(f'"{need["text_span"]}"' for need in choice.get("needs", []))
            why = {
                "named": "named in your request",
                "answered": "your choice",
                "need": f"chosen from your words: {quotes}",
                "default": "the default: your request names no method and states no correction it needs",
            }.get(choice.get("source"), "")
            if (plan.decision or {}).get("batch_file"):  # 2026-12-06: ComBat-seq first, on the raw counts
                kept = any(item.field == "groups_file" for item in input_evidence)
                chose_none = (plan.decision or {}).get("batch_condition") == "none"
                column = (plan.decision or {}).get("batch_column") or _sheet_batch_column(plan.decision["batch_file"])
                lines.append("- First: ComBat-seq (sva) batch correction of the raw counts"
                             + (f" (batches from the sheet's column {column!r})" if column else "")
                             + (", keeping the groups file as the biological condition" if kept else
                                ", with no condition kept, as you chose: every difference between batches is "
                                "removed, even one that is biological" if chose_none else
                                ", with no condition kept: every difference between batches is removed, even one "
                                "that is biological; give a groups file (sample, group) to keep it")
                             + f"; {METHOD_LABELS[chosen].split(' (')[0]} then normalizes its adjusted counts.")
            lines.append(f"- Method: {METHOD_LABELS[chosen]}" + (f" -- {why}" if why else ""))
            if log := (plan.decision or {}).get("log_transform"):
                from ..normalization_request import AUTO_LOG_NEXT

                why = (AUTO_LOG_NEXT.get((plan.decision or {}).get("then_action"), "")
                       if (plan.decision or {}).get("log_choice") == "auto" else "asked for in your request")
                lines.append(f"- Then: {LOG_TRANSFORMS[log]} of the normalized values" + (f" -- {why}" if why else ""))
                if chosen == "fpkm":  # 2026-12-06: what the pseudocount of 1 does on this scale
                    lines.append("- Note: FPKM values below 1, common for lowly expressed genes, all end between 0 "
                                 "and 1 after log2(x+1), so the differences among those genes shrink.")
            if choice.get("source") == "default" and chosen == "snail":
                has_groups = any(item.field == "groups_file" for item in input_evidence)
                lines.append(f"- Why SNAIL here: {default_snail_reason(has_groups)}")
        if plan.raw_counts is not None:
            lines.append(raw_counts_line(plan.raw_counts, plan.workflow))
        from ..normalization_request import unlogged_input_line

        if line := unlogged_input_line(plan):  # 2026-12-06: normalized here without the log step
            lines.append(line)

    if plan.workflow == "DIMENSION-REDUCTION" and (plan.decision or {}).get("color_by"):  # 2026-12-06
        from ..dimred_request import color_plan_lines

        lines.extend(["", "Colouring", *color_plan_lines(plan.decision or {})])
    if plan.workflow == "SPONGE-PRIORS":  # 2026-11-08: SPONGE takes no input file; its settings and the download
        lines.extend(["", "Settings", *sponge_plan_lines(plan.decision or {})])
    if plan.workflow == "SCORPION":  # 2026-11-10: the networks it builds, said, since they may be read from words
        from ..data.scorpion_grouping import scorpion_plan_lines
        lines.extend(["", "Networks", *scorpion_plan_lines(plan.decision or {})])

    inspection = next(
        (item for item in results if item.action.startswith("inspect_")), None
    )
    if inspection:
        lines.extend(["", "Validation"])
        marker = "✓" if inspection.status == "success" else "✗"
        test_only_labels = "accepted as test-only identifiers" in inspection.raw_output.casefold()
        if inspection.status == "success" and test_only_labels:
            verdict = (
                "Input formats passed; unresolved gene labels are accepted for "
                "Synthetic Test mode only (not biological evidence)."
            )
        elif inspection.status == "success":
            verdict = "Input formats and identifier compatibility passed."
        else:
            verdict = "Input validation failed."
        lines.append(f"{marker} {verdict}")
        for highlight in _compact_validation_highlights(results):
            lines.append(f"- {highlight}")

    lines.extend(["", "Result"])
    if has_failure:
        lines.append("✗ The workflow stopped before successful completion.")
    elif has_dry_run:
        lines.append("○ Command preview ready; no analysis was executed.")
    else:
        lines.append("✓ The workflow completed successfully.")
        if plan.workflow == "NORMALIZE-EXPRESSION" and (diagnostic := _batch_diagnostic(plan)):
            lines.append(f"- Batch diagnostic: {diagnostic}.")  # 2026-12-11 (live): the record's numbers, shown

    warnings = list(
        dict.fromkeys(warning for item in results for warning in item.warnings)
    )
    errors = [error for item in results for error in item.errors]
    for warning in warnings:
        # netZooPy reports its default TSV header behavior as a WARNING, but
        # this is informational and does not indicate a failed workflow.
        if "saved with the column names" in warning.casefold():
            lines.append("Notice: Output format: TSV with column headers.")
        else:
            lines.append(f"Warning: {warning}")
    for error in errors:
        lines.append(f"Error: {error}")

    command = _extract_command_preview(results)
    if has_dry_run and command:
        lines.extend(["", "Command", command])

    output_evidence = [
        item
        for item in plan.evidence
        if item.value and item.field in {"output_file", "lioness_output", "output_dir"}
    ]
    if output_evidence:
        heading = "Planned outputs" if has_dry_run else "Outputs"
        lines.extend(["", heading])
        for item in output_evidence:
            path = _resolve_user_path(item.value)
            suffix = ""
            if not has_dry_run and path.is_file():
                suffix = f" ({path.stat().st_size} bytes)"
            elif not has_dry_run and not path.exists():
                suffix = " (not created)"
            label = ("Normalized expression matrix" if plan.workflow == "NORMALIZE-EXPRESSION" and item.field == "output_file"
                     else "Coordinates table" if plan.workflow == "DIMENSION-REDUCTION" and item.field == "output_file"
                     else _compact_field_label(item.field))
            lines.append(f"- {label}: {item.value}{suffix}")
            if plan.workflow == "DIMENSION-REDUCTION" and item.field == "output_file":  # 2026-11-30: plot and record
                from ..data.dimension_reduction import color_plot_path, plot_path, record_path, split_color_by

                lines += [f"- Scatter plot: {plot_path(item.value)}",
                          *(f"- Scatter plot coloured by {column}: {color_plot_path(item.value, column)}"
                            for column in split_color_by((plan.decision or {}).get("color_by") or "")),
                          f"- Run record: {record_path(item.value)}"]
    from ..cli.chain_steps import PRODUCES, takes

    then = (plan.decision or {}).get("then_action")
    hands = then and any(takes(then, field) for *_, field in PRODUCES.get((plan.decision or {}).get("action"), ()))
    if then and not hands:
        # 2026-11-29 (live): "SPONGE-PRIORS on the normalized matrix" -- the next step reads nothing this one makes.
        lines.extend(["", "Then", f"- {workflow_name(then)} next: "
                      + ("planned after this step runs, once you confirm it." if has_dry_run
                         else "reply 'continue' to plan it.")])
    elif then == "reduce_dimensions":
        # 2026-11-30 (user): the step's table is this step's output and its output path has a default, so nothing is
        # asked then; the method the request named is said.
        from ..data.dimension_reduction import METHOD_LABELS as DIMRED_LABELS

        method = (plan.decision or {}).get("chain_settings", {}).get("DIMENSION-REDUCTION.reduction_method", "pca")
        made = "the normalized matrix" if plan.workflow == "NORMALIZE-EXPRESSION" else "this step's output"
        lines.extend(["", "Then", f"- {DIMRED_LABELS.get(method, 'PCA')} ({workflow_name(then)}) on {made}: "
                      + ("planned after this step runs, once you confirm it" if has_dry_run
                         else "reply 'continue' to plan it")
                      + f"; it reads {made} as its table, so no other input is needed."])
    elif plan.workflow == "SPONGE-PRIORS" and then:
        lines.extend(["", "Then", f"- {workflow_name(then)} with the two priors: "
                      + ("planned after this step runs, once you confirm it; its other inputs are asked then."
                         if has_dry_run else "reply 'continue' to plan it; its other inputs are asked then.")])
    elif plan.workflow == "NORMALIZE-EXPRESSION" and then:
        lines.extend(["", "Then", f"- {workflow_name(then)} on the normalized matrix: "
                      + ("planned after this step runs, once you confirm it; its other inputs are asked then."
                         if has_dry_run else "reply 'continue' to plan it; its other inputs are asked then.")])
    elif plan.workflow != "SPONGE-PRIORS" and then:
        # 2026-11-28: any step a request continues ("build LIONESS networks, then run PORCUPINE").
        lines.extend(["", "Then", f"- {workflow_name(then)} on this step's output: "
                      + ("planned after this step runs, once you confirm it; its other inputs are asked then."
                         if has_dry_run else "reply 'continue' to plan it; its other inputs are asked then.")])
    if (later := (plan.decision or {}).get("later_actions")) and (plan.decision or {}).get("then_action"):
        lines.extend(f"- then {workflow_name(action)}, offered once the step before it has run." for action in later)

    if has_failure:
        log_files = [item.log_file for item in results if item.log_file]
        if log_files:
            lines.extend(["", "Diagnostic logs"])
            lines.extend(f"- {path}" for path in log_files)
        if evaluation:
            lines.extend(["", f"Next: {evaluation.reason}"])
    return "\n".join(lines)


def render_execution_response(
    plan: WorkflowPlan,
    results: list[ToolExecutionResult],
    evaluation: EvaluationResult | None,
    verbose: bool | None = None,
) -> str:
    """Select the compact default or the full --verbose execution report."""
    use_verbose = VERBOSE_OUTPUT if verbose is None else verbose
    renderer = (
        render_verbose_execution_response
        if use_verbose
        else render_compact_execution_response
    )
    return renderer(plan, results, evaluation)


def render_needs_input_response(plan: WorkflowPlan) -> str:
    lines = [
        _ui_text("No tool was executed because the Planner requires additional input."),
        "",
    ]
    lines.append(plan.question or _ui_text("Please provide the missing input paths."))
    return "\n".join(lines)


def render_input_confirmation_response(plan: WorkflowPlan) -> str:
    lines = [
        "No tool was executed because the local input selection needs confirmation.",
        "",
        plan.question or "Are these the files you want to use? [y/N]",
    ]
    return "\n".join(lines)


def _sheet_batch_column(path: str) -> str | None:
    """The batch column a sample sheet given as the batch file is read at, when it picks one by name (2026-12-11)."""
    from ..data.batch_correction import label_column, sheet_columns
    from ..data.paths import _resolve_user_path

    try:
        columns = sheet_columns(_resolve_user_path(path))
    except (OSError, ValueError):
        return None
    return label_column(columns, "batch")[0] if columns else None


def _batch_diagnostic(plan) -> str:
    """What the batches explained before and after ComBat-seq, read from the run's record (2026-12-11)."""
    import json

    from ..data.batch_correction import variance_line
    from ..data.normalization import normalization_record_path

    output = next((item.value for item in plan.evidence if item.field == "output_file" and item.value), None)
    if not output or not (plan.decision or {}).get("batch_file"):
        return ""
    try:
        record = json.loads(normalization_record_path(_resolve_user_path(output)).read_text())
    except (OSError, ValueError):
        return ""
    batch = record.get("batch_correction") or {}
    return variance_line(batch.get("variance_before") or {}, batch.get("variance_after"))
