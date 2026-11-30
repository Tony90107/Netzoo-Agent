"""Outcome-aware next-turn interaction."""

from __future__ import annotations

import re

from workflow_registry import (
    ACTION_DEFINITIONS,
    OUTPUT_CAPABILITIES,
    REQUIRED_INPUTS,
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
from ..interpretation import INPUT_LABELS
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
]


def initial_next_turn_prompt() -> NextTurnPrompt:
    return NextTurnPrompt(
        kind="initial",
        question=_ui_text("What would you like to accomplish with NetZoo?"),
    )


def _registered_handoff_input_fields(actions: list[str]) -> list[str]:
    """Return the ordered input union for a registry-declared handoff path."""
    if len(actions) < 2:
        return []
    for producer, consumer in zip(actions, actions[1:]):
        capability = OUTPUT_CAPABILITIES.get(producer)
        if capability is None or consumer not in capability.handoff_targets:
            return []
    fields = []
    for action in actions:
        for field_name in REQUIRED_INPUTS.get(action, ()):
            if field_name in OUTPUT_ROLE_FIELDS or field_name in fields:
                continue
            fields.append(field_name)
    return fields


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
    semantic_goal = state.get("semantic_goal") or {}
    semantic_candidates = semantic_goal.get("candidates") or []
    semantic_relationship = semantic_goal.get("relationship")
    request_mode = semantic_goal.get("request_mode")

    if plan_evaluation and plan_evaluation.status == "rejected":
        return NextTurnPrompt(
            kind="plan_rejected",
            question=_ui_text(
                "Would you like to revise the rejected plan or describe a different deliverable?"
            ),
        )

    if decision.run_verdict is not None and decision.run_verdict.held and not results:
        # Items 1-2 (2026-10-14): a held run is offered for the user to confirm; a pick continues as a selected
        # workflow (planned, previewed, never run unasked).
        offers = list(decision.recommended_actions)
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text("Pick the workflow to run, ask a follow-up question, or describe another NetZoo goal."
                              if len(offers) > 1 else
                              "Confirm the run, ask a follow-up question, or describe another NetZoo goal."
                              if offers else "Describe the result you want, or ask a follow-up question."),
            continuation_action=offers[0] if offers else None,
            allow_workflow_continuation=bool(offers),
            held_run=decision.run_verdict.action in offers,
        )

    from ..interpretation.unmapped_routes import confirmed_partial_tie, offers_nothing

    check = decision.capability_check
    if confirmed_partial_tie(decision) and not results:
        return NextTurnPrompt(
            kind="completed",
            question="Ask about the supported part, or describe a different result for the unavailable part.",
            allow_workflow_continuation=False,
        )
    if decision.action == "no_tool" and not results and (
        (check is not None and check.unconfirmed()) or offers_nothing(decision)
    ):
        return NextTurnPrompt(
            kind="clarify_outcome",
            question=_ui_text("Ask about a workflow's outputs or clarify the result you want; "
                              "the next turn checks it against your original request."),
            allow_workflow_continuation=False,
        )

    from ..interpretation.run_choice import run_choice_actions

    if not results and run_choice_actions(decision):
        # Verdict layer step 1 (r17 PL1, PQ1, PQ2): the user asked for a run and several workflows fit; the pick
        # continues as an accepted workflow (planned, previewed, never run unasked), not as an explanation.
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text("Pick the workflow to run, ask how they differ, or describe another NetZoo goal."),
        )

    from ..interpretation.guidance_interaction import guidance_interaction

    interaction = guidance_interaction(decision)
    if interaction:
        # No continuation_action or expected_field: a bare path cannot confirm a
        # failed semantic interpretation or silently adopt the candidate's output.
        return NextTurnPrompt(kind="clarify_outcome" if interaction.question else "completed",
                              question=_ui_text(interaction.next_step), allow_workflow_continuation=False)

    if decision.advisory_capability_gap and decision.action == "no_tool":
        # The guidance may already answer the modeling question without posing
        # another one. Never direct the user to a nonexistent question above.
        return NextTurnPrompt(kind="completed",
                              question="Ask a follow-up about the modeling approach or describe another NetZoo goal.",
                              allow_workflow_continuation=False)

    if (
        decision.capability_match_status == "unsupported"
        and decision.alternative_actions
        and request_mode != "guidance"
    ):
        action = decision.alternative_actions[0]
        capability = OUTPUT_CAPABILITIES[action]
        workflow = _workflow_name(action)
        requested_granularity = (
            decision.requested_outcome.granularity
            if decision.requested_outcome
            else None
        )
        granularity = (
            f" ({requested_granularity.replace('_', ' ')})"
            if requested_granularity in capability.granularities
            else ""
        )
        return NextTurnPrompt(
            kind="alternative_outcome",
            question=_ui_text(
                f"The supported alternative is {workflow}{granularity}. "
                f"Confirm that you want {workflow}, or describe another NetZoo goal."
            ),
            alternative_action=action,
            alternative_granularity=(
                requested_granularity
                if requested_granularity in capability.granularities
                else None
            ),
        )

    composition_actions = list(dict.fromkeys(decision.recommended_actions))
    composition_fields = _registered_handoff_input_fields(composition_actions)
    if decision.action == "no_tool" and composition_fields:
        workflows = " → ".join(_workflow_name(action) for action in composition_actions)
        first_workflow = _workflow_name(composition_actions[0])
        field_list = ", ".join(f"`{field_name}`" for field_name in composition_fields)
        optional_outputs = []
        for field_name in ("output_dir", "output_file"):
            if any(
                field_name in ACTION_DEFINITIONS[action].required_inputs
                for action in composition_actions
            ):
                optional_outputs.append(f"`{field_name}`")
        output_clause = (
            " You may also provide " + " and ".join(optional_outputs) + "."
            if optional_outputs
            else ""
        )
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text(
                f"To prepare the registered {workflows} pipeline, provide explicit "
                f"role=path assignments for {field_list}.{output_clause}\n"
                "NetZoo will inspect the complete input bundle and request confirmation. "
                f"After the {first_workflow} plan is ready, "
                "enter /execute to run that validated step. Once its declared handoff "
                "artifact exists, NetZoo will validate the downstream step and require "
                "a separate ready plan and /execute authorization."
            ),
            continuation_action=composition_actions[0],
            required_fields=composition_fields,
        )

    if (
        decision.action == "no_tool"
        and semantic_relationship == "alternatives"
        and len(semantic_candidates) > 1
    ):
        if decision.clarification_question:
            return NextTurnPrompt(
                kind="clarify_outcome",
                question=_ui_text(
                    f"{decision.clarification_question}\n"
                    "Answer this clarification or describe another NetZoo goal."
                ),
                allow_workflow_continuation=False,
            )
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text(
                "Enter the requested clarification or describe another NetZoo goal."
            ),
        )

    if (
        decision.capability_match_status == "ambiguous"
        and decision.clarification_question
    ):
        if decision.core is not None and decision.core.basis == "lean":
            # The lean decider's question is the model's, in the request's language: quoted as data, not checked as
            # agent-authored English (a Chinese question crashed the turn, dev D029, 2026-11-20).
            return NextTurnPrompt(kind="clarify_outcome", question=_ui_text_with_user_data(
                f"{user_data_token(0)}\nAnswer this clarification or describe another NetZoo goal.",
                [decision.clarification_question]))
        return NextTurnPrompt(
            kind="clarify_outcome",
            question=_ui_text(
                f"{decision.clarification_question}\n"
                "Answer this clarification or describe another NetZoo goal."
            ),
        )

    if decision.action == "no_tool" and request_mode == "guidance":
        return NextTurnPrompt(
            kind="completed",
            question=_ui_text(
                "Enter a follow-up question, provide inputs only if you want to "
                "execute the complete recommended pipeline, or describe another "
                "NetZoo goal."
            ),
        )

    if decision.action == "no_tool" and decision.recommended_actions:
        action = decision.recommended_actions[-1]
        required_inputs = [
            field_name
            for field_name in REQUIRED_INPUTS.get(action, ())
            if field_name not in OUTPUT_ROLE_FIELDS
        ]
        expected_field = required_inputs[0] if required_inputs else None
        workflow = _workflow_name(action)
        workflow_start = (
            f"provide the {INPUT_LABELS.get(expected_field, expected_field)} path "
            f"to start the recommended {workflow} workflow"
            if expected_field
            else f"ask to start the recommended {workflow} workflow"
        )
        return NextTurnPrompt(
            kind="recommended_workflow",
            question=_ui_text(
                f"Enter a follow-up question, {workflow_start}, or describe another "
                "NetZoo goal."
            ),
            continuation_action=action,
            expected_field=expected_field,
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

    if decision.action in {"query_context7", "web_search"}:
        return NextTurnPrompt(
            kind="retrieval",
            question=_ui_text(
                "Would you like to ask about these sources or connect them to a "
                "NetZoo workflow?"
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

    if decision.action == "no_tool" and not decision.in_scope:
        return NextTurnPrompt(
            kind="unsupported",
            question=_ui_text(
                "Would you like to see the supported capabilities or describe a "
                "different NetZoo deliverable?"
            ),
        )

    return NextTurnPrompt(
        kind="completed",
        question=_ui_text(
            "Enter a follow-up question or describe another NetZoo goal."
        ),
    )


def chain_next_task(prompt: NextTurnPrompt) -> str:
    """The typed text that plans the preparation step a chain offers next (SPONGE, SNAIL), read by code in the lean
    call like an approved confirmation (2026-11-28): the steps after it, what the chain holds for them, its place."""
    from ..graph.lean_call import CHAIN_NEXT
    from ..lean.stated_settings import as_assignments

    from ..contracts.interaction import CHAIN_FIELDS

    carried = prompt.carried_parameters
    later = [action for action in [carried.get("then_action"), *(carried.get("later_actions") or [])] if action]
    step = f" CHAIN_STEP={carried['chain_step']};" if carried.get("chain_step") else ""
    workflow = _workflow_name(prompt.continuation_action)
    own = {f"{workflow}.{name}": value for name, value in carried.items() if name not in CHAIN_FIELDS}
    if prompt.continuation_action == "reduce_dimensions":  # 2026-11-30: the table the step before it made
        own.update({f"{workflow}.{name}": value for name, value in prompt.carried_inputs.items()})
    return (f"{CHAIN_NEXT}{prompt.continuation_action}. The user accepted the next step of the request."
            + "".join(f" then run {_workflow_name(action)} on it." for action in later)
            + as_assignments({**own, **dict(carried.get("chain_settings") or {})}) + step)


def build_follow_up_context(
    state: dict,
    prompt: NextTurnPrompt,
    prior_user_goal: str,
) -> FollowUpContext:
    """Build trusted conversational context without prior assistant prose."""
    plan = WorkflowPlan.model_validate(state["plan"])
    decision = TaskDecision.model_validate(plan.decision)
    candidates = list(
        dict.fromkeys(
            decision.recommended_actions
            or decision.matched_actions
            or decision.hypothesis_actions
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
        prior_user_goal=prior_user_goal[-4000:],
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
    if prompt.kind == "clarify_outcome":
        if not resolution.selected_action:
            return resolution.resolved_task
        granularity = (
            f" CONFIRMED_GRANULARITY={resolution.selected_granularity}."
            if resolution.selected_granularity
            else ""
        )
        return (
            f"CONFIRMED_OUTCOME_ACTION={resolution.selected_action}.{granularity} "
            "Explain the confirmed supported outcome and recommend its workflow. "
            "Do not execute it yet."
        )
    if prompt.alternative_action:
        granularity = (
            f" CONFIRMED_GRANULARITY={prompt.alternative_granularity}."
            if prompt.alternative_granularity
            else ""
        )
        return (
            f"CONFIRMED_OUTCOME_ACTION={prompt.alternative_action}.{granularity} "
            "Explain the confirmed supported outcome and recommend its workflow. "
            "Do not execute it yet."
        )
    selected_action = resolution.selected_action or prompt.continuation_action
    if not selected_action:
        return None
    if selected_action not in RUN_ACTIONS and selected_action == prompt.continuation_action:
        return chain_next_task(prompt)
    stripped = original_reply.strip()
    looks_like_path = bool(
        re.search(r"[/\\]|\.(?:tsv|tab|txt|csv|gmt|npy)$", stripped, flags=re.IGNORECASE)
    )
    continuation = (
        f"PREVIOUS_ACTION={selected_action}. Continue the recommended "
        f"{_workflow_name(selected_action)} workflow. The user accepted "
        "the previous capability recommendation."
    )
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
        or prompt.kind == "clarify_outcome"
        or prompt.alternative_action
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
            if field not in OUTPUT_ROLE_FIELDS and field not in {"groups_file", "snail_aggregation"}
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
    """*task* with the input files the earlier request named for the continued workflow, as discovered values.

    The planner trusts a path only when it is in the turn's text, and a role read from the words (not role=path)
    is the user's to confirm, as it would be in a fresh request with the same words.
    """
    if continuation is None:
        return task, continuation
    found = {field: path for field, path in _prior_inputs(continuation.action, context.prior_user_goal).items()
             if field not in continuation.parameters and path not in task}
    if not found:
        return task, continuation
    task = (task + " Inputs named in the earlier request: "
            + "; ".join(f"{field} is {path}" for field, path in found.items()) + ". "
            + " ".join(f"CARRIED_DISCOVERED_FIELD={field}." for field in found))
    # The continuation is checked against the turn's text, so it carries the same text.
    return task, continuation.model_copy(update={"task": routing_window(task)})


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
