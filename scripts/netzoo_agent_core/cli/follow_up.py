"""Outcome-aware next-turn interaction."""

from __future__ import annotations

import re

from workflow_registry import (
    ACTION_DEFINITIONS,
    OUTPUT_CAPABILITIES,
    RUN_ACTIONS,
    workflow_name as _workflow_name,
)

from ..contracts import (
    ContextualReplyResolution,
    FollowUpContext,
    NextTurnPrompt,
    OUTPUT_ROLE_FIELDS,
    PlanEvaluationResult,
    TaskDecision,
    ToolExecutionResult,
    WorkflowConversationFact,
    WorkflowPlan,
    _ui_text,
)
from ..contracts.interaction import WorkflowContinuation
from .chain_steps import next_inputs, next_parameters, produced_input, takes
from ..data.normalization import METHOD_LABELS
from ..presentation import _ui_text_with_user_data, user_data_token
from ..interpretation.input_bindings import request_input_bindings
from ..interpretation.request_parameters import (
    extract_explicit_request_parameters,
    extract_explicit_workflow_controls,
)
from ..outcomes import effective_results, terminal_failed
from ..interpretation.request_requirements import carried_parameters
from ..routing_window import routing_window
from ..settings import INPUT_ROLE_FIELDS

__all__ = [
    "initial_next_turn_prompt",
    "build_follow_up_context",
    "build_next_turn_prompt",
    "render_next_turn_prompt",
    "follow_up_returns_to_main",
    "resolve_next_turn_input",
    "CONTINUATION_OPENING",
    "chain_next",
    "continuation_message",
]


def initial_next_turn_prompt() -> NextTurnPrompt:
    return NextTurnPrompt(
        kind="initial",
        question=_ui_text("What would you like to accomplish with NetZoo?"),
    )


def build_next_turn_prompt(state: dict) -> NextTurnPrompt:
    """Choose the next CLI question from the completed turn's structured outcome."""
    plan = WorkflowPlan.model_validate(state["plan"])
    decision = TaskDecision.model_validate(plan.decision)
    plan_evaluation = (
        PlanEvaluationResult.model_validate(state["plan_evaluation"])
        if state.get("plan_evaluation")
        else None
    )
    results = [
        ToolExecutionResult.model_validate(item)
        for item in state.get("tool_results", [])
    ]
    results = effective_results(results)
    result_evaluation = state.get("evaluation")

    if plan_evaluation and plan_evaluation.status == "rejected":
        return NextTurnPrompt(
            kind="plan_rejected",
            question=_ui_text(
                "Would you like to revise the rejected plan or describe a different deliverable?"
            ),
        )

    if decision.action == "no_tool" and not results:
        # A lean question or explanation, or a continued turn's CLARIFY or DECLINE, is answered in words or by picking
        # a workflow its card offers (2026-11-30, smoke S4: the older "clarify_outcome" prompt turned that pick into
        # CONFIRMED_OUTCOME_ACTION text for a model). Architecture repair stage 2: the older routing path's prompts --
        # recommended workflows, held runs, tied runs, alternatives, compositions -- went with it.
        question = decision.clarification_question
        return NextTurnPrompt(
            kind="completed",
            # the question as the call wrote it (it may be in the user's language), then the agent's own line
            question=(f"{question}\n" if question else "") + _ui_text(
                "Answer this, pick an option, or describe another NetZoo goal." if question
                else "Enter a follow-up question or describe another NetZoo goal."),
            allow_workflow_continuation=True,
        )

    if terminal_failed(results, result_evaluation):
        validation_errors = [
            error
            for item in results
            if item.action.startswith("inspect_")
            for error in item.errors
        ]
        if validation_errors:
            # The error quotes the user's paths and identifiers (Log 192).
            question = _ui_text_with_user_data(
                f"Input validation did not pass: {user_data_token(0)} "
                "Are these local files intended for this workflow? "
                "If not, provide the correct role=path assignments.",
                [validation_errors[0]],
            )
        else:
            question = _ui_text(
                f"The {plan.workflow} workflow stopped. Would you like to correct "
                "its inputs or try a different workflow?"
            )
        return NextTurnPrompt(kind="failed", question=question)

    if any(item.status == "dry_run" for item in results):
        handed = produced_input(decision, decision.then_action) if decision.then_action else {}
        then = (
            f" After it runs, {_workflow_name(decision.then_action)} is planned next with the normalized matrix."
            if decision.action == "normalize_expression" and "expression_file" in handed
            else f" After it runs, {_workflow_name(decision.then_action)} is planned next with the two priors."
            if decision.action == "build_priors" and "motif_file" in handed
            else f" After it runs, {_workflow_name(decision.then_action)} is planned next with its output."
            if handed else f" After it runs, {_workflow_name(decision.then_action)} is planned next."
            if decision.then_action else ""
        )
        if decision.later_actions:
            then += " Then " + ", then ".join(_workflow_name(action) for action in decision.later_actions) + "."
        if plan.raw_counts is not None:
            then += " Or pick 'Normalize first' to normalize the expression matrix before this workflow."
        return NextTurnPrompt(
            kind="dry_run",
            question=_ui_text(
                f"Your {plan.workflow} plan is ready. Enter /execute to execute this "
                f"validated workflow.{then}\n"
                "Or describe the input changes you want."
            ),
        )

    if (results and result_evaluation.get("status") == "completed" and decision.action == "normalize_expression"
            and decision.then_action and decision.output_file and takes(decision.then_action, "expression_file")):
        # "Normalize, then run X": the normalization ran; X is offered with its output as X's expression matrix, and
        # X's other inputs from the folder the matrix came from (2026-11-28).
        workflow = _workflow_name(decision.then_action)
        carried = next_inputs(decision, decision.then_action, produced_input(decision, decision.then_action))
        others = [value for field, value in carried.items() if field != "expression_file"]
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text_with_user_data(
                f"{METHOD_LABELS[decision.normalization_method or 'snail']} normalization is done. "
                f"Reply 'continue' to plan {workflow} with {user_data_token(0)} as its "
                "expression matrix"
                + (" and " + ", ".join(user_data_token(index + 1) for index in range(len(others)))
                   + " from the same folder as your data" if others else "")
                + ", ask a follow-up question, or describe another NetZoo goal.",
                [decision.output_file, *others],
            ),
            continuation_action=decision.then_action,
            expected_field="expression_file",
            carried_inputs=carried,
            carried_parameters=next_parameters(decision, decision.then_action),
        )

    if (results and result_evaluation.get("status") == "completed" and decision.action == "build_priors"
            and decision.then_action and decision.output_dir and takes(decision.then_action, "motif_file")):
        # "Build the priors, then run X" (SPONGE, 2026-11-08): X is offered with the two prior files, and with the
        # matrix an earlier step made or the user's folder holds (2026-11-28).
        carried = next_inputs(decision, decision.then_action, produced_input(decision, decision.then_action))
        motif, ppi = carried["motif_file"], carried["ppi_file"]
        others = [value for field, value in carried.items() if field not in ("motif_file", "ppi_file")]
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text_with_user_data(
                f"The SPONGE priors are built. Reply 'continue' to plan {_workflow_name(decision.then_action)} with "
                f"{user_data_token(0)} as its motif prior and {user_data_token(1)} as its PPI network"
                + (" and " + ", ".join(user_data_token(index + 2) for index in range(len(others))) if others else "")
                + ", ask a follow-up question, or describe another NetZoo goal.",
                [motif, ppi, *others],
            ),
            continuation_action=decision.then_action,
            expected_field="motif_file",
            carried_inputs=carried,
            carried_parameters=next_parameters(decision, decision.then_action),
        )

    if results and result_evaluation.get("status") == "completed" and decision.then_action:
        # 2026-11-28: any other step the request continues ("build LIONESS networks, then run PORCUPINE"): the next
        # step is offered with this step's output and its other files from the folder the data came from.
        workflow = _workflow_name(decision.then_action)
        carried = next_inputs(decision, decision.then_action, produced_input(decision, decision.then_action))
        values = list(carried.values())
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text_with_user_data(
                f"The {plan.workflow} workflow is complete. Reply 'continue' to plan {workflow}"
                + (" with " + ", ".join(user_data_token(index) for index in range(len(values))) if values else "")
                + ", ask a follow-up question, or describe another NetZoo goal.",
                values,
            ),
            continuation_action=decision.then_action,
            expected_field=next(iter(carried), None),
            carried_inputs=carried,
            carried_parameters=next_parameters(decision, decision.then_action),
        )

    if results and result_evaluation.get("status") == "completed":
        return NextTurnPrompt(
            kind="completed",
            question=_ui_text(
                f"The {plan.workflow} workflow is complete. Would you like to inspect "
                "or refine the result, or start another workflow?"
            ),
        )

    return NextTurnPrompt(
        kind="completed",
        question=_ui_text(
            "Enter a follow-up question or describe another NetZoo goal."
        ),
    )


def chain_next_task(prompt: NextTurnPrompt) -> str:
    """The words of the turn that plans the preparation step a chain offers next (SPONGE, SNAIL, dimension
    reduction), with the settings the chain holds for it and the steps after it, written as assignments the way a
    user types them (2026-11-28). Which step it is, the steps after it and its place travel as typed state
    (`chain_next`; stage 2: no CHAIN_NEXT, NEXT_ACTION or CHAIN_STEP markers for code to read back)."""
    from ..lean.stated_settings import as_assignments

    from ..contracts.interaction import CHAIN_FIELDS

    carried = prompt.carried_parameters
    later = [action for action in [carried.get("then_action"), *(carried.get("later_actions") or [])] if action]
    workflow = _workflow_name(prompt.continuation_action)
    own = {f"{workflow}.{name}": value for name, value in carried.items() if name not in CHAIN_FIELDS}
    if prompt.continuation_action == "reduce_dimensions":  # 2026-11-30: the table the step before it made
        own.update({f"{workflow}.{name}": value for name, value in prompt.carried_inputs.items()})
    return (f"{CONTINUATION_OPENING}{workflow} step of the request."
            + "".join(f" Then {_workflow_name(action)}." for action in later)
            + as_assignments({**own, **dict(carried.get("chain_settings") or {})}))


def chain_next(prompt: NextTurnPrompt, resolution: ContextualReplyResolution, task: str):
    """The typed chain step `chain_next_task`'s words stand for, bound to them, when the reply accepted it (as
    `resolve_next_turn_input` reads it); else None."""
    from ..contracts.interaction import ChainNext

    if (resolution.kind != "accept_workflow" or not prompt.allow_workflow_continuation
            or not prompt.continuation_action or prompt.continuation_action in RUN_ACTIONS
            or (resolution.selected_action or prompt.continuation_action) != prompt.continuation_action):
        return None
    carried = prompt.carried_parameters
    later = [action for action in [carried.get("then_action"), *(carried.get("later_actions") or [])] if action]
    return ChainNext(action=prompt.continuation_action, later=list(dict.fromkeys(later)),
                     step=carried.get("chain_step") or None, task=routing_window(task))


def build_follow_up_context(
    state: dict,
    prompt: NextTurnPrompt,
    prior_user_goal: str,
) -> FollowUpContext:
    """Build trusted conversational context without prior assistant prose."""
    from ..lean.brief import bounded

    plan = WorkflowPlan.model_validate(state["plan"])
    decision = TaskDecision.model_validate(plan.decision)
    from ..reply_cards.lean_choices import lean_workflow_actions

    candidates = list(
        dict.fromkeys(
            decision.recommended_actions
            or decision.matched_actions
            or decision.hypothesis_actions
            # 2026-11-30: the workflows a lean answer is about, which its option card offers to plan
            or lean_workflow_actions(decision.core)
        )
    )
    # Direct read-only actions (WEB-SEARCH/CONTEXT7) are valid router actions,
    # but they are not local workflows and therefore cannot be represented by
    # WorkflowConversationFact or offered as a workflow continuation.  Keep
    # them out of the workflow-only conversational contract instead of letting
    # a direct action reach a narrower RecommendedAction literal and crash the
    # CLI after the tool result has already been recorded.
    workflow_candidates = [action for action in candidates if action in RUN_ACTIONS]
    return FollowUpContext(
        # Phase 7.1: the head (the original request) and the tail (the newest reply) both stay; the tail alone dropped
        # the request first.
        prior_user_goal=bounded(prior_user_goal, 4000, head=1500),
        prompt_kind=prompt.kind,
        prompt_question=prompt.question,
        allow_workflow_continuation=prompt.allow_workflow_continuation,
        candidate_actions=workflow_candidates,
        candidate_workflows=[
            WorkflowConversationFact(
                action=action,
                workflow=ACTION_DEFINITIONS[action].workflow,
                required_inputs=list(ACTION_DEFINITIONS[action].required_inputs),
                granularities=sorted(
                    OUTPUT_CAPABILITIES[action].granularities
                    if action in OUTPUT_CAPABILITIES
                    else ()
                ),
            )
            for action in workflow_candidates
        ],
        # A preparation step the chain offers next is not a workflow continuation (chain_next_task).
        continuation_action=prompt.continuation_action if prompt.continuation_action in RUN_ACTIONS else None,
        expected_field=prompt.expected_field,
        required_fields=prompt.required_fields,
        alternative_action=prompt.alternative_action,
    )


def render_next_turn_prompt(prompt: NextTurnPrompt) -> str:
    """Render navigation help without repeating it inside every outcome template."""
    if prompt.kind == "initial":
        return prompt.question
    return "\n".join(
        [
            "----------------------------------------",
            _ui_text("Next step"),
            prompt.question,
            _ui_text("Enter/back: start a new task | exit: close"),
        ]
    )


def follow_up_returns_to_main(prompt: NextTurnPrompt, answer: str) -> bool:
    if prompt.kind == "initial":
        return False
    return answer.strip().casefold() in {
        "",
        "back",
        "menu",
        "new",
        "main",
        "返回",
        "主選單",
        "新任務",
    }


CONTINUATION_OPENING = "Continue with the "


def continuation_message(action: str) -> str:
    """The words a picked workflow's turn opens with (the transcript, the trace, a session title)."""
    return f"{CONTINUATION_OPENING}{_workflow_name(action)} workflow."


def resolve_next_turn_input(
    prompt: NextTurnPrompt,
    resolution: ContextualReplyResolution,
    original_reply: str,
) -> str | None:
    """Turn validated reply intent into a bounded scientific Router task."""
    if resolution.kind in {"follow_up", "new_goal"}:
        return resolution.resolved_task
    if resolution.kind != "accept_workflow":
        return None
    if not prompt.allow_workflow_continuation:
        return resolution.resolved_task or original_reply
    selected_action = resolution.selected_action or prompt.continuation_action
    if not selected_action:
        return None
    if selected_action not in RUN_ACTIONS and selected_action == prompt.continuation_action:
        return chain_next_task(prompt)
    stripped = original_reply.strip()
    looks_like_path = bool(
        re.search(r"[/\\]|\.(?:tsv|tab|txt|csv|gmt|npy)$", stripped, flags=re.IGNORECASE)
    )
    # The turn's words; which workflow continues travels as the typed WorkflowContinuation (stage 2: no
    # PREVIOUS_ACTION marker for code to read back).
    continuation = f"{continuation_message(selected_action)} The user picked it from the options offered."
    if prompt.required_fields:
        continuation += (
            " Registered pipeline input roles: "
            + ", ".join(prompt.required_fields)
            + ". User-supplied role=path assignments follow:\n"
            + stripped
        )
    elif looks_like_path and prompt.expected_field:
        continuation += f" {prompt.expected_field} is {stripped}."
    else:
        continuation += f"\nUser reply: {stripped}"
    return continuation


def build_workflow_continuation(
    prompt: NextTurnPrompt,
    context: FollowUpContext,
    resolution: ContextualReplyResolution,
    task: str,
    *,
    requirements: dict | None = None,
) -> WorkflowContinuation | None:
    """Carry an accepted, trusted selection separately from model input text.

    *requirements* is the RequestRequirements of the turn being followed up:
    its stated values were read from that turn's full message, where
    ``prior_user_goal`` keeps only its last 4,000 characters (plan item 2).
    """
    if (
        resolution.kind != "accept_workflow"
        or not prompt.allow_workflow_continuation
        or not context.allow_workflow_continuation
    ):
        return None
    action = resolution.selected_action or prompt.continuation_action
    trusted = {*context.candidate_actions, context.continuation_action}
    if action not in trusted or action not in RUN_ACTIONS:
        return None
    # A registered artifact handoff starts with its producer. Choosing a
    # downstream candidate must not bypass the separately validated stages.
    if prompt.required_fields and prompt.continuation_action:
        action = prompt.continuation_action
    prior = context.prior_user_goal
    if requirements is not None:
        parameters = carried_parameters(requirements)
    else:
        bindings = request_input_bindings(prior)
        parameters = {
            field: bindings.values[field]
            for field in bindings.explicit_fields
        }
        parameters.update(extract_explicit_request_parameters(prior))
    parameters.update(extract_explicit_workflow_controls(prior, action))
    if prompt.carried_inputs and action == prompt.continuation_action:
        # The earlier step's output is this workflow's input; that step's own output path and settings are not
        # this workflow's (PANDA must not write over the normalized matrix it reads).
        parameters = {
            field: value for field, value in parameters.items()
            if field not in OUTPUT_ROLE_FIELDS and field not in {"groups_file", "snail_aggregation", "log_transform", "batch_file"}
        }
        parameters.update(prompt.carried_inputs)
    if prompt.carried_parameters and action == prompt.continuation_action:
        parameters.update(prompt.carried_parameters)  # the rest of the request's chain and this step's settings
    return WorkflowContinuation(
        action=action, task=routing_window(task), parameters=parameters,
    )


def with_prior_inputs(
    task: str, continuation: WorkflowContinuation | None, context: FollowUpContext,
) -> tuple[str, WorkflowContinuation | None]:
    """The continuation with the input files the earlier request named for the continued workflow, as found values.

    A role read from the words (not role=path) is the user's to confirm, as it would be in a fresh request with the
    same words: the files are named in the turn's words and travel as `WorkflowContinuation.carried`, which the
    planner shows as found (stage 2: before, CARRIED_DISCOVERED_FIELD markers in the text said which were found).
    """
    if continuation is None:
        return task, continuation
    found = {field: path for field, path in _prior_inputs(continuation.action, context.prior_user_goal).items()
             if field not in continuation.parameters and path not in task}
    if not found:
        return task, continuation
    # The paths stay in the turn's words too (the planner binds a workflow's own role from them, e.g. PORCUPINE's
    # sample network from "network_file is ..."); the continuation is checked against the turn's text.
    task += " Inputs named in the earlier request: " + "; ".join(f"{field} is {path}" for field, path in found.items()) + "."
    return task, continuation.model_copy(update={"task": routing_window(task), "carried": found})


def _prior_inputs(action: str, prior: str) -> dict[str, str]:
    """The input files the earlier request gives this workflow, read as a fresh request with the same words would be.

    Live 2026-11-06: "I have ... networks in /data/porc/lioness_panda_network.txt. Which pathways in
    /data/porc/pathways.gmt ...?" got a PORCUPINE guidance card, and "Plan PORCUPINE with my data" then asked for
    both files again: their roles came from the words, not role=path, so no explicit binding carried them.
    """
    from ..contracts import TaskDecision
    from ..interpretation import hydrate_router_decision

    if not prior:
        return {}
    decision = TaskDecision(action=action, in_scope=True, should_execute=True, confidence=1.0,
                            reason="Inputs named in the earlier request.")
    hydrated = hydrate_router_decision(decision, prior)
    return {field: value for field in sorted(INPUT_ROLE_FIELDS)
            if (value := getattr(hydrated, field, None)) and isinstance(value, str)}
