"""The lean decider in the graph (2026-11-20; user: replace the existing system with this lean version).

With NETZOO_LEAN_DECIDER=on, `classify_task` hands a request to `classify_lean`: one model call and the lean rules
(`netzoo_agent_core.lean`), turned into the decision the planner and the reply already read.

- DO: the first step's action. A preparation step first (SPONGE priors, normalization) carries the next analysis
  step as `then_action` (the plan shows it under "Then"); every other later step is said in the plan notes as its
  own later request. Settings the request
  gives (their words found in it) are set on the decision when the decision accepts them; the notes say which were
  not. A `contract_rules` run verdict for this request approves the run; the plan's file checks still decide whether
  it can start.
- ASK, DECLINE, EXPLAIN: no workflow is selected; `interpretation.lean_view` replies from the call.

The old path keeps what only it handles: /execute continuations, method comparisons, a picked choice card and a
recommended-workflow continuation. If the lean call fails, the old path answers the turn.
"""

from __future__ import annotations

import re
import time
from typing import Any, get_args, get_origin

__all__ = ["LEAN_FLAG", "classify_lean", "lean_applies", "lean_enabled"]

LEAN_FLAG = "NETZOO_LEAN_DECIDER"
_PREVIOUS_ACTION = "PREVIOUS_ACTION="  # cli/follow_up.py: a recommended workflow the user continues


def lean_enabled() -> bool:
    from ..switches import on

    return on(LEAN_FLAG)


def lean_applies(state: dict, task: str) -> bool:
    """The flag is on and the turn is not one only the old path handles (a chain's next step is lean's: R18,
    `confirmed_steps`). An input confirmation never reaches here: its turn reuses the confirmed plan's decision
    (graph/confirmed_inputs.py, repair phase 3)."""
    from ..interpretation.nearest_workflows import CONFIRMED_CHOICE

    if lean_enabled() and confirmed_steps(task):
        return True
    return (lean_enabled() and not state.get("workflow_continuation") and not state.get("method_comparison")
            and CONFIRMED_CHOICE not in task and _PREVIOUS_ACTION not in task)


CHAIN_NEXT = "CHAIN_NEXT. NEXT_ACTION="
_NEXT = re.compile(r"CHAIN_NEXT\. NEXT_ACTION=([a-z_]+)\.")
_THEN = re.compile(r"\bthen run ([A-Za-z][A-Za-z-]*) on it\b")
_CHAIN_STEP = re.compile(r"\bCHAIN_STEP=(\d{1,2});")


def confirmed_steps(task: str) -> list[str]:
    """R18: the step a chain offers next, which the user accepted ("continue"), and the steps after it ("then run
    LIONESS-PANDA on it."), read by code from `follow_up.chain_next_task`'s text; no model reads it again. (Until
    2026-11-30 an approved input confirmation came this way too, as "DATA_CONFIRMATION_APPROVED. PREVIOUS_ACTION=...";
    it is now data, `contracts.InputConfirmation`, and its turn reuses the confirmed plan's decision.)"""
    from workflow_registry import ACTION_DEFINITIONS, workflow_name

    # 2026-11-28: "continue" to a preparation step the chain offers next (SNAIL -> SPONGE -> LIONESS-PANDA) is read the
    # same way (`follow_up.chain_next_task`): SPONGE and SNAIL are planned here, not as a workflow continuation.
    # 2026-11-30 (repair 1.4): only the newest words count; a chain text in "Previous NetZoo goal" plans nothing.
    from ..lean.request_facts import latest_words

    newest = latest_words(task or "")
    found = _NEXT.findall(newest)
    action = found[-1] if found else ""
    if action not in ACTION_DEFINITIONS:
        return []
    steps = [workflow_name(action)]
    names = {workflow_name(key) for key in ACTION_DEFINITIONS}
    # 2026-11-28: every later step the plan carried, in order ("then run LIONESS-PANDA on it; then run PORCUPINE on
    # it"); before, only the last one was kept, so a three-step request lost its middle step.
    then = [name for name in _THEN.findall(newest) if name in names and name != steps[0]]
    return steps + list(dict.fromkeys(then))


def _client(context):
    if (client := getattr(context, "lean_client", None)) is not None:  # tests give a fake one
        return client
    from openai import OpenAI

    from ..provider_config import llm_api_key, llm_base_url

    return OpenAI(api_key=llm_api_key(), base_url=llm_base_url(), timeout=90, max_retries=1)


def _action(step: str | None) -> str | None:
    from workflow_registry import ACTION_DEFINITIONS, workflow_name

    return next((action for action in ACTION_DEFINITIONS if step and workflow_name(action) == step), None)


def _value(field: str, value: str) -> Any:
    """A setting's words as the decision field takes them (a list field gets the comma-separated items)."""
    from ..contracts import TaskDecision

    annotation = TaskDecision.model_fields[field].annotation
    kinds = get_args(annotation) or (annotation,)
    if any(get_origin(kind) is list for kind in kinds):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value.strip()


def _with_settings(task: str, raw: dict, decision, step: str, later: list[str], kept: frozenset[str] = frozenset()):
    """The decision with each stated setting of `step` it accepts; notes for the ones it does not and for those read
    as a later step's. A setting read as a workflow outside the steps is the model's misreading and is left out.
    A later step in `kept` (one the plan carries, 2026-11-28) keeps its settings in `chain_settings` for when it is
    planned."""
    from pydantic import ValidationError

    from ..contracts import TaskDecision
    from ..lean import _found
    from ..method_names import UNREGISTERED

    applied, notes, carried = [], [], {}
    for item in raw.get("settings") or []:
        if not _found(task, item.get("quote", "")):
            continue
        if item.get("setting") == UNREGISTERED:
            applied.append(item)  # plan_notes says it is not applied
            continue
        workflow, _, field = item["setting"].partition(".")
        if workflow in kept:
            carried[item["setting"]] = str(item.get("value", "")).strip()
            continue
        if workflow in later:
            notes.append(f'Not applied now: "{item["quote"]}" (read as a {workflow} setting; {workflow} is not part '
                         "of this run).")
        if workflow != step:
            continue
        try:
            decision = TaskDecision.model_validate({**decision.model_dump(), field: _value(field, item["value"])})
            applied.append(item)
        except (ValidationError, KeyError):
            notes.append(f'"{item["quote"]}" could not be set as {item["setting"]} (value "{item["value"]}"), so the '
                         "default is used.")
    if carried:
        decision = decision.model_copy(update={"chain_settings": {**decision.chain_settings, **carried}})
        for workflow in dict.fromkeys(name.split(".", 1)[0] for name in carried):
            notes.append(f"{workflow} (a later step) will use " + ", ".join(
                f"{name.split('.', 1)[1]} = {value}" for name, value in carried.items()
                if name.startswith(workflow + ".")) + " (from your request).")
    return decision, applied, notes


_HELD = re.compile(r"(?<![\w.-])([A-Z][A-Z-]*)\.([a-z_]+)=([^;\n]+);")


#: A preparation step's options, read from the request's own words when its decision is built (SPONGE and SNAIL have
#: no registry controls). A later preparation step is planned from the chain's typed text, where those words are gone,
#: so the options are read once from the request and carried as "<STEP>.<field>" (2026-11-28).
_PREP_FIELDS = {
    "SPONGE-PRIORS": ("sponge_tf_names", "jaspar_release", "genome_assembly", "promoter_upstream",
                      "promoter_downstream", "taxon", "sponge_blockers"),
    "NORMALIZE-EXPRESSION": ("normalization_method", "snail_aggregation"),
    "DIMENSION-REDUCTION": ("reduction_method", "n_components", "perplexity", "n_neighbors", "observations",
                            "scale_data", "seed", "groups_file", "table_file"),
}


_BLOCKER_SEP = " || "


def _prep_options(task: str, steps: list[str], needs_method: str | None = None) -> dict[str, str]:
    """The options of each later preparation step in `steps`, read from the request's words now (`needs_method`: the
    one normalization the request's stated needs fit)."""
    from ..contracts.normalization import NormalizationChoice
    from ..normalization_request import build_normalization_decision, method_named
    from ..prior_request import build_prior_decision

    out = {}
    for step in steps:
        if step == "SPONGE-PRIORS":
            built = build_prior_decision(task, None)
        elif step == "NORMALIZE-EXPRESSION" and (method := method_named(task) or needs_method):
            built = build_normalization_decision(task, method, NormalizationChoice(source="named"))
        elif step == "DIMENSION-REDUCTION":
            from ..dimred_request import build_dimred_decision

            built = build_dimred_decision(_HELD.sub(" ", task))
            built = built.model_copy(update={"table_file": None})  # a later step reads the output before it
        else:
            continue
        for field in _PREP_FIELDS[step]:
            value = getattr(built, field, None)
            if field == "sponge_blockers":  # what the request's words rule out (or that they say the organism)
                out[f"{step}.{field}"] = _BLOCKER_SEP.join(item.replace(";", ",") for item in value) if value else "none"
            elif value not in (None, [], ""):
                out[f"{step}.{field}"] = ",".join(value) if isinstance(value, list) else str(value)
    return out


def _with_prep_options(task: str, decision, step: str):
    """The decision with the options the chain carried for this preparation step (read back from its typed text)."""
    from pydantic import ValidationError

    from ..contracts import TaskDecision

    for owner, field, value in _HELD.findall(task or ""):
        if owner == step and field in _PREP_FIELDS.get(step, ()):
            if field == "sponge_blockers":  # the original request's verdict, not one re-read from the typed text
                value = None if value.strip() == "none" else [item.strip() for item in value.split(_BLOCKER_SEP)]
            else:
                value = _value(field, value)
            try:
                decision = TaskDecision.model_validate({**decision.model_dump(), field: value})
            except (ValidationError, KeyError):
                continue
    return decision


def _typed_dimred(held: dict[str, str]) -> dict:
    """The options a chain carried for DIMENSION-REDUCTION, typed as the decision takes them."""
    typed: dict = {}
    for field, value in held.items():
        try:
            if field in ("n_components", "n_neighbors", "seed"):
                typed[field] = int(float(value))
            elif field == "perplexity":
                typed[field] = float(value)
            elif field == "scale_data":
                typed[field] = value.casefold() in ("true", "yes", "on", "1")
            else:
                typed[field] = value
        except ValueError:
            continue
    return typed


def _names_folder(words: str, folder) -> bool:
    """The words name the folder itself ("use the files in data/x"), not only a file inside it."""
    from ..data.paths import _resolve_user_path

    return any(_resolve_user_path(token.rstrip("./") or token).resolve() == folder
               for token in re.findall(r"(?<![\w./~-])((?:/|~/)?[\w.~-]+(?:/[\w.~-]+)*/?)", words) if "/" in token)


def _chain_held(task: str, kept: frozenset[str]) -> dict[str, str]:
    """What the chain holds for its later steps besides settings (2026-11-28): the folder the user's data is in
    ("CHAIN.data_folder"; first from the folder the request names) and the files an earlier step made for a later one
    ("LIONESS-PANDA.expression_file=..."), read back from an approved confirmation's text."""
    from ..cli.chain_steps import DATA_FOLDER
    from ..interpretation.input_bindings import request_input_bindings
    from ..settings import INPUT_ROLE_FIELDS

    held = {}
    words = _HELD.sub(" ", task or "")  # a file held for a later step does not name the user's folder
    if (folder := request_input_bindings(words).directory) is not None and _names_folder(words, folder):
        held[DATA_FOLDER] = str(folder)
    for owner, field, value in _HELD.findall(task or ""):
        if f"{owner}.{field}" == DATA_FOLDER or (owner in kept and (field in INPUT_ROLE_FIELDS
                                                                    or field in _PREP_FIELDS.get(owner, ()))):
            held[f"{owner}.{field}"] = value.strip()
    return held


def _do_decision(task: str, found, raw: dict, requirements):
    from ..contracts import TaskDecision
    from ..contracts.capability_check import RunVerdict
    from ..contracts.normalization import NormalizationChoice
    from ..lean import plan_notes, prep_steps
    from ..normalization_request import build_normalization_decision, method_named
    from ..prior_request import build_prior_decision

    steps = found.steps
    first = steps[0]
    later = steps[1:]
    # The next step is the one right after this one, and the ones after it are carried as later_actions and offered
    # in turn (2026-11-28: "build LIONESS networks, then run PORCUPINE" carries PORCUPINE too). A preparation step
    # counts while no analysis has come yet (SNAIL -> SPONGE -> LIONESS-PANDA keeps SPONGE); one listed after an
    # analysis prepares nothing that analysis reads and is not carried.
    analysis_seen = first not in prep_steps()
    chain = []
    for step in later:
        if step in prep_steps() and analysis_seen:
            continue
        analysis_seen = analysis_seen or step not in prep_steps()
        chain.append(step)
    then = chain[0] if chain else None
    then_action = _action(then)
    after = chain[1:]
    carried = [action for step in after if (action := _action(step))]
    if first == "SPONGE-PRIORS":
        decision = build_prior_decision(task, then_action)
    elif first == "DIMENSION-REDUCTION":
        from ..dimred_request import build_dimred_decision

        held = {field: value.strip() for owner, field, value in _HELD.findall(task or "")
                if owner == first and field in _PREP_FIELDS[first]}
        decision = build_dimred_decision(_HELD.sub(" ", task), _typed_dimred(held))
    elif first == "NORMALIZE-EXPRESSION":
        method = method_named(task)
        if not method and (needs := raw.get("normalization", {}).get("needs")):  # 2026-11-30: from stated needs
            from ..contracts.normalization import NeedReading
            from ..normalization_request import decision_from_needs

            decision = decision_from_needs(task, [NeedReading.model_validate(need) for need in needs])
        else:
            decision = build_normalization_decision(task, method or "snail",
                                                    NormalizationChoice(source="named" if method else "default"))
        decision = decision.model_copy(update={"then_action": then_action})
    else:
        action = _action(first)
        decision = TaskDecision(action=action, in_scope=True, should_execute=True, intent_type="run_analysis",
                                confidence=1.0, reason=f"Run {first} (lean decider).", capability_match_status="exact",
                                matched_actions=[action], execution_requested=True)
    if first not in prep_steps() and then_action:
        decision = decision.model_copy(update={"then_action": then_action})
    if carried:
        decision = decision.model_copy(update={"later_actions": carried})
    position = _CHAIN_STEP.findall(task)  # the step's place in the request's steps: carried (CHAIN_STEP=2), else 1
    if position or then_action:
        decision = decision.model_copy(update={"chain_step": int(position[-1]) if position else 1})
    kept = frozenset(step for step in ([then] if then else []) + after)
    decision, applied, setting_notes = _with_settings(task, raw, decision, first, later, kept)
    needs_method = raw.get("normalization", {}).get("method")
    if then_action and (held := {**_prep_options(task, [then, *after], needs_method), **_chain_held(task, kept)}):
        decision = decision.model_copy(update={"chain_settings": {**held, **decision.chain_settings}})
    if first in _PREP_FIELDS:
        decision = _with_prep_options(task, decision, first)
    notes = plan_notes(task, [first], applied, raw) + setting_notes
    notes += [f"This plan runs {first} only. {step} comes next: ask for it once {first} has finished."
              for step in later if step not in kept]  # the plan's own "Then" line says the steps it carries
    return decision.model_copy(update={"run_verdict": RunVerdict(
        action=decision.action, verdict="contract_rules", request_sha256=requirements.source_sha256,
        credited=list(steps))}), notes


from ..llm import REASONING_MODELS, reading_cap, reasoning_model  # noqa: E402,F401 -- moved to llm (2026-11-27)


def lean_max_tokens(model: str) -> int:
    """The output cap for a lean call: 6000 for free and reasoning models (the cap is a ceiling, only used tokens are
    billed), 1200 otherwise."""
    return 6000 if model.endswith(":free") or model.split(":")[0] in REASONING_MODELS else 1200


VERIFIED_RULES = frozenset({"R2", "R3", "R5", "R7", "R8", "R9", "R10"})
"""Rules whose refusal reason the code writes from the contracts (2026-11-22: R8-R10 were missing, so their refusals
reached the user with no reason). R6 is not here: its pick is the model's reading, so it names the user's words only."""


def _declined(task: str, found, raw: dict, verified: bool) -> list:
    """A verified refusal keeps its reason line; the model's own refusal keeps only the request's words it names
    (found in the request), so the reply says what could not be matched, never why."""
    from ..contracts.core_decision import DeclinedPart
    from ..lean import _found

    quote = found.decline_quote or raw.get("decline_quote", "")  # R6 names the result it found no workflow for
    quote = quote if _found(task, quote) else ""
    if verified:
        return [DeclinedPart(quote=quote, line=found.reply)]
    from ..interpretation.reason_layers import UNMATCHED

    return [DeclinedPart(quote=quote, line=f'"{quote}" -- {UNMATCHED}')] if quote else []


def _decision(task: str, found, raw: dict, requirements, task_state):
    from ..contracts import TaskDecision
    from ..contracts.core_decision import CoreDecision, DeclinedPart, FactQuestion
    from ..interpretation.task_answers import clarification_rounds
    from ..lean import _found, latest_words

    evidence = {"lean": {"rules": found.rules, "reply": found.reply, "question": found.question,
                         "steps": found.steps, "model": (found.calls[0]["model"] if found.calls else ""),
                         # A refusal R2, R3, R5 or R7 made: its reason is code's, from the contract and the user's
                         # words. Any other refusal (the model's, or R6's, which rests on the blind reading) never
                         # shows a reason (never a wrong reason).
                         "verified": found.kind == "DECLINE" and any(rule.split(":", 1)[0] in VERIFIED_RULES
                                                                      for rule in found.rules)}}
    if found.kind == "DO":
        decision, notes = _do_decision(task, found, raw, requirements)
        evidence["lean"]["notes"] = notes
        core = CoreDecision(kind="DO", workflows=found.steps, run_allowed=True, basis="lean", evidence=evidence)
        return decision.model_copy(update={"core": core})
    asking = found.kind == "ASK"
    decision = TaskDecision(
        action="no_tool", in_scope=found.kind != "DECLINE", should_execute=False, intent_type="answer_question",
        confidence=1.0, capability_match_status={"ASK": "ambiguous", "DECLINE": "unsupported"}.get(found.kind),
        clarification_question=(found.question or found.reply)[:300] if asking else None,
        reason={"ASK": "A question is asked before any workflow is chosen.",
                "DECLINE": "The request cannot be done as stated; the reply says why.",
                "EXPLAIN": "A question about the methods, answered from the workflow descriptions."}[found.kind])
    unsure = raw.get("unsure_quote", "")
    core = CoreDecision(
        kind=found.kind, basis="lean", workflows=found.steps, evidence=evidence,
        facts=[FactQuestion(question=found.question or found.reply, workflows=found.steps,
                            user_quote=unsure if _found(latest_words(task), unsure) else "")] if asking else [],
        declined=_declined(task, found, raw, evidence["lean"]["verified"]) if found.kind == "DECLINE" else [])
    if asking:
        core = clarification_rounds(core, task_state)
    return decision.model_copy(update={"core": core})


def _usage(state, calls: list[dict], context):
    from ..contracts import LLMUsage
    from ..trace_contracts import LLMCallUsage

    usage = LLMUsage.model_validate(state.get("token_usage") or {})
    for call in calls:
        usage.calls.append(LLMCallUsage(
            role="lean_decider", model=call["model"], input_tokens=call["input_tokens"],
            output_tokens=call["output_tokens"], total_tokens=call["input_tokens"] + call["output_tokens"],
            usage_provenance="actual", cost_provenance="actual" if call["cost_usd"] else "unavailable",
            cost_micro_usd=int(round(call["cost_usd"] * 1e6)) if call["cost_usd"] else None,
            duration_ms=call["duration_ms"], status="success"))
        usage.input_tokens += call["input_tokens"]
        usage.output_tokens += call["output_tokens"]
        usage.total_tokens += call["input_tokens"] + call["output_tokens"]
    return usage


def _asked_steps(task_state) -> list[str]:
    """R17: the plan of the agent question this turn answers -- an open one, else the latest answered one."""
    from ..contracts.task_state import TaskState

    try:
        state = TaskState.model_validate(task_state) if isinstance(task_state, dict) else task_state
    except Exception:  # noqa: BLE001 - an unreadable state carries nothing
        return []
    if state is None or state.status == "closed":
        return []
    asked = [q.workflows for q in state.pending if q.source == "agent" and q.workflows]
    known = [f.what.split("+") for f in state.known() if f.source == "agent" and f.what]
    return (asked or known[-1:] or [[]])[-1]


def _normalization_needs(context, state: dict, task: str, steps: list[str], usage):
    """(record, usage) for a plan with a normalization whose method the request does not name (2026-11-30, user: the
    method follows the description, all five usable): the old path's need reader (one strict call; only quotes found
    in the request are kept) says which corrections the request states, and `methods_for_needs` maps them (gene
    length -> FPKM, groups -> SNAIL, same distribution -> quantile, depth -> RLE or TMM, asked). None when nothing
    is to read, the call is not configured or it failed: SNAIL stays the default."""
    from ..normalization_request import method_named, methods_for_needs
    from .normalization_need_call import invoke_need_reader

    if "NORMALIZE-EXPRESSION" not in steps or method_named(task) or confirmed_steps(task):
        return None
    if re.search(r"NORMALIZE-EXPRESSION\.normalization_method=", task):  # a chain already carries it
        return None
    read, usage, _ = invoke_need_reader(context, state, task, usage, list(state.get("budget_warnings") or []))
    if read is None or not read[1]:
        return None
    candidates = methods_for_needs(read[1])
    return {"needs": [need.model_dump() for need in read[1]], "quotes": [need.text_span for need in read[1]],
            "candidates": candidates, "method": candidates[0] if len(candidates) == 1 else None}, usage


def classify_lean(context, state: dict, user_task: str) -> dict | None:
    """The classify node's result from the lean decider, or None when its call fails (the old path then answers)."""
    from .. import lean
    from ..interpretation.request_requirements import read_request_requirements
    from ..lean import stated_settings
    from ..llm import latest_user_message
    from ..provider_config import llm_base_url
    from .context import record_event

    requirements = read_request_requirements(latest_user_message(state["messages"]))
    model = context.router_model_name
    started = time.time()
    if steps := confirmed_steps(user_task):  # R18: the approved plan continues; no model reads it again
        found, raw, cost = lean.LeanDecision(kind="DO", steps=steps, rules=["R18: input files approved"]), {}, 0.0
        raw = {"settings": stated_settings.read(user_task, steps)}  # the settings the continuation carries
    else:
        try:
            found, raw, cost = lean.decide(
                user_task, _client(context), model,
                max(getattr(context, "router_max_tokens", 0) or 0, lean_max_tokens(model)),
                usage_extra="openrouter.ai" in llm_base_url(), plan_details=False,
                asked_steps=_asked_steps(state.get("task_state")))
        except Exception as error:  # noqa: BLE001 - recorded; the old path answers the turn
            record_event(context, state, "lean.failed", "classify", {
                "model": model, "error": f"{type(error).__name__}: {error}"[:300],
                "seconds": round(time.time() - started, 2)})
            return None
        if found.kind == "DO":  # 2026-11-28: settings the words state are read by code too, not only by the model
            raw = {**raw, "settings": stated_settings.merged(raw.get("settings"),
                                                             stated_settings.read(user_task, found.steps))}
    usage = _usage(state, found.calls, context)
    if found.kind == "DO" and (chosen := _normalization_needs(context, state, user_task, found.steps, usage)):
        raw, usage = {**raw, "normalization": chosen[0]}, chosen[1]
    decision = _decision(user_task, found, raw, requirements, state.get("task_state"))
    record_event(context, state, "lean.decision", "classify", {
        "kind": found.kind, "steps": found.steps, "rules": found.rules, "form": raw, "model": model,
        "cost_micro_usd": int(round(cost * 1e6)), "seconds": round(time.time() - started, 2)})
    record_event(context, state, "core.decision", "classify", decision.core.model_dump(mode="json"))
    for call in usage.calls[len((state.get("token_usage") or {}).get("calls") or []):]:
        record_event(context, state, "llm.completed", "classify", call.model_dump(mode="json"))
    record_event(context, state, "decision.recorded", "classify", {
        "action": decision.action, "confidence": decision.confidence, "in_scope": decision.in_scope,
        "reason": decision.reason, "reason_code": "lean_decider",
        "recommended_actions": decision.recommended_actions})
    return {
        "decision": decision.model_dump(),
        "request_requirements": requirements.model_dump(mode="json"),
        "workflow_continuation": None,
        "method_comparison": None,
        "token_usage": usage.model_dump(),
        "budget_warnings": state.get("budget_warnings") or [],
        "semantic_goal": {},
        "requested_outcome": None,
        "outcome_hypotheses": [],
        "capability_match": {},
        "study_purpose": None,
    }
