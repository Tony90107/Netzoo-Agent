"""Build the card for one finished turn.

Called by the conversation machine with the graph result, the next prompt it
just derived from that result, and the loaded policy. The reply text is left
alone; the card is what a driver may show first. When anything here fails the
turn is unaffected: the machine drops the card and the full text is shown, as
before cards existed.
"""

from __future__ import annotations

from workflow_registry import RUN_ACTIONS

from ..contracts import ProjectPolicySnapshot, TaskDecision, ToolExecutionResult, WorkflowPlan
from ..contracts.state import NextTurnPrompt
from ..log_request import AUTO_LOG_WORKFLOWS
from ..normalization_request import (
    batch_first_request, batch_offer, log_option_request, normalize_first_request, redo_with_log_request,
)
from ..outcomes import effective_results
from .choices import (
    describe,
)
from .contracts import ReplyCard, ReplyChoices, ReplyOption
from .next_steps import next_steps, plan_step
from .phrases import clip, join_names, workflow_name

__all__ = ["build_reply_card"]

_INPUT_FIELDS = {
    "expression_file", "motif_file", "ppi_file", "mirna_file", "coexpression_file", "design_file",
    "network_file", "mutation_file", "exon_size_file", "cancer_gene_file", "pathway_file",
    "omics_layer_1", "omics_layer_2",
}
_OUTPUT_FIELDS = ("output_file", "lioness_output", "output_dir")


def _single_action(decision: TaskDecision, policy) -> str | None:
    for actions in (decision.matched_actions, decision.recommended_actions[-1:], decision.hypothesis_actions):
        found = [a for a in dict.fromkeys(actions) if a in policy.workflows]
        if len(found) == 1:
            return found[0]
    return None


def _run_card(plan: WorkflowPlan, results: list[ToolExecutionResult], evaluation: dict | None) -> ReplyCard | None:
    runs = [item for item in results if item.action.startswith("run_")]
    if not runs:
        return None
    workflow = plan.workflow
    if any(item.status == "dry_run" for item in runs) and not any(item.status == "success" for item in runs):
        values = {item.field: item.value for item in plan.evidence if item.value}
        inputs = [str(values[field]).rsplit("/", 1)[-1] for field in values if field in _INPUT_FIELDS]
        outputs = [str(values[field]) for field in _OUTPUT_FIELDS if field in values]
        points = [
            clip("Inputs: " + ", ".join(inputs) + ".", 300) if inputs else "",
            clip("Will write: " + ", ".join(outputs) + ".", 300) if outputs else "",
            "Execution needs your explicit approval, and runs once.",
        ]
        if (signal := plan.raw_counts) is not None:  # 2026-11-05: the reason for the "Normalize first" option
            points.insert(2, clip(
                f"Expression looks like raw counts: sample totals {signal.total_min:,.0f} to {signal.total_max:,.0f} "
                f"({signal.total_max / signal.total_min:.1f}-fold), so depth alone can make genes vary together. "
                f"'Normalize first' normalizes it before {workflow}.", 300))
        return ReplyCard(kind="plan_ready", headline=f"Your {workflow} plan passed validation. Nothing has run yet.",
                         points=[p for p in points if p])
    failed = [item for item in runs if item.status == "failed"]
    if failed or (evaluation or {}).get("status") == "failed":
        errors = [error for item in failed for error in item.errors][:2]
        points = [clip("Error: " + error, 300) for error in errors]
        hint = next((item.recovery_hint for item in failed if item.recovery_hint), None)
        if hint:
            points.append(clip("Suggested fix: " + hint, 300))
        points.append("No unfinished step is reported as completed.")
        return ReplyCard(kind="run_failed", headline=f"{workflow} did not finish.", points=points, ran_nothing=False)
    artifacts = [path for item in runs for path in item.artifacts]
    shown = [path.removeprefix("/work/") for path in artifacts[:3]]
    points = [clip("Outputs: " + ", ".join(shown) + (f" (+{len(artifacts) - 3} more)" if len(artifacts) > 3 else "") + ".", 300)]
    points.extend(clip("Warning: " + warning, 300) for item in runs for warning in item.warnings[:1])
    return ReplyCard(kind="run_completed", headline=f"{workflow} finished and passed its result checks.",
                     points=points[:5], ran_nothing=False)


def _core_card(kind: str, decision: TaskDecision, policy, task: str) -> ReplyCard | None:
    """The card for a reply the core call's view wrote (architecture repair stage 2: the older renderers' kinds --
    per-reading routes, guidance, capability-check gaps and holds -- are no longer written)."""
    if kind == "decline" and decision.core is not None:  # core decision phase 3: the DECLINE view's card
        parts = decision.core.declined
        from ..interpretation.general_background import wanted

        # couldn't-match-2026-11-18: with no verified reason the headline says what was checked, not "cannot"
        headline = ("I couldn't match this to a result a registered workflow produces, so none is offered."
                    if wanted(decision.core) else "This cannot be done as you asked, so no workflow is offered for it.")
        return ReplyCard(kind="capability_gap", headline=headline,
                         points=[clip(part.line, 300) for part in parts if part.line][:4])
    if kind == "unchecked" and decision.core is not None:  # core decision phase 3: the UNCHECKED view's card
        return ReplyCard(kind="unresolved", headline="I could not judge this request this turn, so nothing was selected.",
                         points=["Asking again re-runs the check; restating the result you want usually helps."])
    if kind == "lean_ask" and decision.core is not None:  # the lean decider's question (2026-11-20)
        from .answer_buttons import folder_offer_choices  # R15c: a button for the one folder offered
        from .lean_choices import lean_workflow_choices  # 2026-11-30: workflows the question chooses between

        return ReplyCard(kind="clarification", headline="One question before anything runs.",
                         points=[clip(fact.question, 300) for fact in decision.core.facts][:1],
                         choices=folder_offer_choices(decision.core) or lean_workflow_choices(decision.core))
    if kind == "lean_explain" and decision.core is not None:  # 2026-11-30: plan a workflow the answer is about
        from .lean_choices import lean_workflow_choices

        if (choices := lean_workflow_choices(decision.core)) is not None:
            return ReplyCard(kind="method_choice", headline="", points=[], choices=choices)
    if kind == "clarify_goal" and decision.clarification_question:  # core decision phase 1
        from ..interpretation.clarify_goal import named_comparison

        named = named_comparison(decision.core.clarify) if decision.core and decision.core.clarify else []
        return ReplyCard(kind="clarification",
                         headline=(f"How {' and '.join(named)} differ, and the question that picks one."
                                   if len(named) == 2 else
                                   "I need to know which result you want before choosing a workflow."),
                         points=[clip(decision.clarification_question, 300)])
    return None


_INPUT_ALTERNATIVE_CARDS = frozenset({"clarification", "method_choice", "workflow_guidance", "composition"})
_UNMENTIONED_POINTS = ("Not mentioned in your request:", "Every option also needs ")


def _with_input_alternative(card: ReplyCard, decision, policy, task: str, result: dict) -> ReplyCard:
    """Ask first whether the inputs exist when no option runs on the data the request names (Log 312)."""
    from ..interpretation.input_alternatives import alternative_phrases, asks_for_data, input_alternative

    found = input_alternative(decision, task, ask=asks_for_data(result, task))
    if found is None:
        return card
    words = alternative_phrases(found, policy)
    if not found.asked:
        # Log 380: everything missing is ruled out -- nothing to ask; say it.
        return card.model_copy(update={"points": [
            *(point for point in card.points if not point.startswith(_UNMENTIONED_POINTS)),
            clip(f"Needs {words['ruled_out']}, which you said you do not have.", 300)]})
    result = words["result"][:1].upper() + words["result"][1:] if words["result"] else ""
    options = [
        ReplyOption(
            key="inputs-named", label=clip(f"Only {words['stated']}", 80),
            description=describe([f"Leads to {words['alternatives']}", result] if words["alternatives"] else
                                 ["Ask what the data you named can give instead"]),
            answer=clip(f"I only have {words['stated']}. {result} is fine." if result else
                        f"I only have {words['stated']}.", 600),
            resolution="follow_up",
        ),
        ReplyOption(
            key="inputs-more", label=clip(f"I also have {words['asked']}", 80),
            description=describe([f"Leads to {words['keeps']}" if words["keeps"]
                                  else "Continues with the workflows this reply names"]),
            answer=clip(f"I also have {words['asked']}.", 600),
            resolution="follow_up",
        ),
    ]
    # A method or clarification card's other points describe the options this replaces.
    kept = card.points[:1] if card.kind in {"method_choice", "clarification"} else card.points
    points = [point for point in kept if not point.startswith(_UNMENTIONED_POINTS)]
    points.append(clip(f"Your request names {words['stated']}; the matched workflows also need more inputs"
                       + (f", while {words['alternatives']} works from it alone." if words["alternatives"] else "."),
                       300))
    return card.model_copy(update={
        "points": points,
        "choices": ReplyChoices(header="Inputs", question=clip(f"Do you also have {words['asked']}?", 400),
                                options=options, ordering="The option that uses only the data you named comes first."),
    })


def _with_outside_steps(card: ReplyCard, decision, task: str) -> ReplyCard:
    """A step no registered workflow performs, as a "not available here" row (Log 320)."""
    from ..interpretation.outside_steps import outside_steps

    rows = [ReplyOption(key=f"outside-{step.key}", label=clip(step.name, 80), available=False,
                        resolution="none", reason=clip(step.reason, 260))
            for step in outside_steps(decision, task) if step.card_row]
    if not rows:
        return card
    return card.model_copy(update={"unavailable": [*card.unavailable, *rows][:8]})


def _with_study_purpose(card: ReplyCard, kind: str, decision, policy, task: str, state=None) -> ReplyCard:
    """The stated question as a point, and conclusions no workflow supports as rows (Log 342).

    Log 368: candidates that give one result for all the samples, asked about
    individuals, get a point naming the per-sample workflows for the same data
    (their planning steps are added by `_one_result_steps`).
    """
    from workflow_registry import UNSUPPORTED_CLAIMS

    from ..interpretation.study_purpose_notes import (
        CLAIM_LABELS, claim_cells, gap_claims, one_result_cells, purpose_from_state, question_claim,
    )

    purpose = purpose_from_state(state, task)
    gaps = gap_claims(purpose)
    if kind == "unresolved":
        if not gaps:
            return card
        label = UNSUPPORTED_CLAIMS[gaps[0][0]][2]
        return card.model_copy(update={
            "headline": clip(f"No registered workflow can do this: {label[:1].lower()}{label[1:]}.", 300),
            "points": [clip(UNSUPPORTED_CLAIMS[gaps[0][0]][3], 300)],
        })
    rows = [ReplyOption(key=f"purpose-{claim}", label=clip(UNSUPPORTED_CLAIMS[claim][2], 80), available=False,
                        resolution="none", reason=clip(UNSUPPORTED_CLAIMS[claim][3], 260))
            for claim, _ in gaps]
    points = list(card.points)
    cells = [(action, cell) for action, cell in claim_cells(decision, purpose) if cell.level != "one_result"]
    pooled = one_result_cells(decision, purpose)
    question = question_claim(purpose)
    if cells and question and len(points) < 6:
        names = join_names([workflow_name(policy, action) for action, _ in cells], "and")
        points.append(clip(f"Your question: {CLAIM_LABELS[question[0]]}; the reply says what {names} "
                           "give toward it and the step after each.", 300))
    if pooled and question and len(points) < 6:
        names = join_names([workflow_name(policy, action) for action, _ in pooled], "and")
        instead = list(dict.fromkeys(action for _, cell in pooled for action in cell.instead))
        alternatives = [workflow_name(policy, action) for action in instead]
        points.append(clip(
            f"{names} {'gives' if len(pooled) == 1 else 'give'} one result for all the samples: with one sample "
            f"per individual that cannot show {CLAIM_LABELS[question[0]]}; {join_names(alternatives, 'and')} "
            f"{'gives' if len(alternatives) == 1 else 'give'} one result per sample from the same data.", 300))
    if not rows and points == card.points:
        return card
    return card.model_copy(update={"points": points, "unavailable": [*card.unavailable, *rows][:8]})


def _one_result_steps(decision, policy, task: str, state, steps: list[ReplyOption]) -> list[ReplyOption]:
    """Log 368: planning steps for the per-sample workflows, added after the card's own steps.

    Only when no listed workflow has an answering cell for the stated question;
    nothing is removed -- an individual with many samples of their own can
    still plan the one-result workflow the reply was about.
    """
    from ..interpretation.study_purpose_notes import claim_cells, one_result_cells, purpose_from_state

    purpose = purpose_from_state(state, task)
    pooled = one_result_cells(decision, purpose)
    if not pooled or any(cell.level != "one_result" for _, cell in claim_cells(decision, purpose)):
        return steps
    planned = {step.action for step in steps}
    instead = dict.fromkeys(action for _, cell in pooled for action in cell.instead)
    return [*steps, *(plan_step(policy, action) for action in instead if action in RUN_ACTIONS and action not in planned)]


def build_reply_card(result: dict, prompt: NextTurnPrompt, policy, *, task: str) -> ReplyCard | None:
    """The card for a finished turn, or None when the turn is a wizard or not a policy run."""
    if not isinstance(policy, ProjectPolicySnapshot):
        return None
    plan = WorkflowPlan.model_validate(result["plan"])
    if plan.status in {"needs_input", "needs_confirmation"}:
        return None
    decision = TaskDecision.model_validate(plan.decision)
    results = effective_results([ToolExecutionResult.model_validate(item) for item in result.get("tool_results", [])])
    kind = str(result.get("reply_kind") or "")
    card = _run_card(plan, results, result.get("evaluation")) if kind == "execution" else None
    if card is None:
        card = _core_card(kind, decision, policy, task)
    if card is not None and card.kind in _INPUT_ALTERNATIVE_CARDS:
        card = _with_input_alternative(card, decision, policy, task, result)
    if card is not None and kind not in {"execution", "clarify_goal", "decline", "unchecked"}:
        card = _with_outside_steps(card, decision, task)
        card = _with_study_purpose(card, kind, decision, policy, task, result)
    outputs = [
        path.removeprefix("/work/")
        for item in results if item.action.startswith("run_") and item.status == "success"
        for path in item.artifacts
    ]
    steps = [*(card.next_steps if card else []),
             *next_steps(prompt, policy, outputs=outputs, has_choices=bool(card and card.choices))]
    if prompt.kind == "dry_run" and (request := normalize_first_request(plan)) and len(request) <= 600:
        # The matrix looks like raw counts (2026-11-05): normalizing first is offered right after "Execute".
        steps.insert(1 if steps and steps[0].key == "execute" else 0, ReplyOption(
            key="normalize-first", label="Normalize first",
            description=f"Normalizes the expression matrix (SNAIL by default"
                        + (", then log2(x+1)" if plan.workflow in AUTO_LOG_WORKFLOWS else "")
                        + f"), then plans {plan.workflow} on the "
                        "normalized matrix with the same other inputs; nothing runs until you approve it.",
            answer=request, resolution="new_request",
        ))
    if prompt.kind == "dry_run" and (batch_first := batch_first_request(plan, task)) and len(batch_first[1]) <= 600:
        # 2026-12-10: the request describes several batches; correcting them before normalizing is offered too.
        steps.insert(1 if steps and steps[0].key == "execute" else 0, ReplyOption(
            key="batch-first", label="Correct batches, then normalize", description=batch_first[0],
            answer=batch_first[1], resolution="new_request"))
    if prompt.kind == "dry_run" and (request := redo_with_log_request(plan)) and len(request) <= 600:
        # 2026-12-06: the matrix was normalized here without the log step that this workflow's chain would take.
        steps.insert(1 if steps and steps[0].key == "execute" else 0, ReplyOption(
            key="redo-with-log", label="Redo with log2(x+1)",
            description=f"Normalizes the same raw matrix again with the same method, takes log2(x+1), then plans "
                        f"{plan.workflow} with the same other inputs; nothing runs until you approve it.",
            answer=request, resolution="new_request"))
    if prompt.kind == "dry_run" and (log_option := log_option_request(plan)) and len(log_option[2]) <= 600:
        label, description, request = log_option  # 2026-12-06: the log step is one click, never set words
        steps.insert(1 if steps and steps[0].key == "execute" else 0, ReplyOption(
            key="log-step", label=label, description=description, answer=request, resolution="new_request"))
    if prompt.kind == "dry_run" and (offer := batch_offer(plan, task)) and len(offer[2]) <= 600:
        label, description, request = offer  # 2026-12-10: batches described or in the sample sheet, not asked for
        steps.insert(1 if steps and steps[0].key == "execute" else 0, ReplyOption(
            key="batch-first", label=label, description=description, answer=request, resolution="new_request"))
    if (card is not None and card.kind in {"workflow_guidance", "composition"} and not card.choices
            and prompt.kind == "completed" and prompt.allow_workflow_continuation
            and decision.capability_match_status == "exact"
            and not any(step.resolution == "plan_workflow" for step in steps)
            and (action := _single_action(decision, policy)) is not None and action in RUN_ACTIONS):
        # A verified single-workflow answer: planning it is the obvious next step,
        # through the same continuation the reply classifier would produce.
        steps.insert(len(card.next_steps), plan_step(policy, action))
    if card is not None and kind != "execution":
        steps = _one_result_steps(decision, policy, task, result, steps)
    chosen = {option.action for option in (card.choices.options if card and card.choices else []) if option.action}
    steps = [step for step in steps if not (step.resolution == "confirm_workflow" and step.action in chosen)]
    if card is None:
        if not steps:
            return None
        card = ReplyCard(kind="general", headline="", points=[])
    return card.model_copy(update={"next_steps": steps[:6]})
