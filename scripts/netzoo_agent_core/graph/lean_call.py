"""The lean decider in the graph (2026-11-20; user: replace the existing system with this lean version).

`classify_task` hands every request to `classify_lean` (the only decision path since repair 4.4): one model call and the lean rules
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

__all__ = ["classify_lean"]



def chain_steps(state: dict, user_task: str) -> tuple[list[str], int | None]:
    """R18: the preparation step a chain offers next, which the user accepted ("continue"), the steps after it and
    its place in the request's steps -- typed state (`contracts.interaction.ChainNext`) bound to this turn's words; no
    model reads it again. ([], None) when the turn carries none or one for other words (a stale chain plans nothing).
    Stage 2 (2026-11-30): before, "CHAIN_NEXT. NEXT_ACTION=x. ... then run Y on it. CHAIN_STEP=2;" text read here by
    regex; until 4.2 an approved input confirmation came that way too, now `contracts.InputConfirmation`."""
    from workflow_registry import workflow_name

    from ..contracts.interaction import ChainNext
    from ..routing_window import routing_window

    raw = state.get("chain_next")
    if not raw:
        return [], None
    chain = ChainNext.model_validate(raw)
    if chain.task != routing_window(user_task):
        return [], None
    first = workflow_name(chain.action)
    return [first, *dict.fromkeys(name for name in map(workflow_name, chain.later) if name != first)], chain.step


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
    "NORMALIZE-EXPRESSION": ("normalization_method", "snail_aggregation", "log_transform"),
    "DIMENSION-REDUCTION": ("reduction_method", "n_components", "perplexity", "n_neighbors", "observations",
                            "scale_data", "seed", "groups_file", "table_file", "metadata_file", "color_by",
                            "color_type"),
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
            if field == "log_transform" and getattr(built, "log_choice", None) != "asked":
                continue  # an added log is decided again when that step is planned, by the step after it (2026-12-06)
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
    from ..contracts.run_verdict import RunVerdict
    from ..contracts.normalization import NormalizationChoice
    from ..lean import plan_notes, prep_steps
    from ..normalization_request import build_normalization_decision, method_named, with_log_choice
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
        decision = with_log_choice(decision.model_copy(update={"then_action": then_action}), task)
    else:
        action = _action(first)
        decision = TaskDecision(action=action, in_scope=True, should_execute=True, intent_type="run_analysis",
                                confidence=1.0, reason=f"Run {first} (lean decider).", capability_match_status="exact",
                                matched_actions=[action], execution_requested=True)
    if first not in prep_steps() and then_action:
        decision = decision.model_copy(update={"then_action": then_action})
    if carried:
        decision = decision.model_copy(update={"later_actions": carried})
    position = [raw["chain_step"]] if raw.get("chain_step") else []  # the step's place: carried (ChainNext.step), else 1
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
    notes += [f"Organism: human{rule.split('organism human', 1)[1]}." for rule in found.rules  # phase 7.5: its source
              if rule.startswith("R3: organism human, as you stated")]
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


VERIFIED_RULES = frozenset({"R2", "R3", "R5", "R6b", "R7", "R8", "R9", "R10"})
"""Rules whose refusal reason the code writes from the contracts (2026-11-22: R8-R10 were missing, so their refusals
reached the user with no reason). R6 is not here: its pick is the model's reading, so it names the user's words only.
R6b is (2026-12-09): code found the two sides, and the reason is the capability sheet's near miss line."""


def _declined(task: str, found, raw: dict, verified: bool, quote: str = "") -> list:
    """A verified refusal keeps its reason line; the model's own refusal keeps only the request's words it names
    (found in the request), so the reply says what could not be matched, never why. `quote`: R20's part not done."""
    from ..contracts.core_decision import DeclinedPart
    from ..lean import _found

    quote = quote or found.decline_quote or raw.get("decline_quote", "")  # R6 names the result no workflow gives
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
        partial = getattr(found, "partial_quote", "")  # R20: DO + partial, the rest named as not done
        core = CoreDecision(kind="DO", workflows=found.steps, run_allowed=True, basis="lean", evidence=evidence,
                            partial=bool(partial),
                            declined=([DeclinedPart(quote=partial, line=found.partial_line)] if partial
                                      and getattr(found, "partial_line", "")  # R6b: code's line with the reason
                                      else _declined(task, found, raw, False, partial) if partial else []))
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
        core = _repeated(clarification_rounds(core, task_state), task_state)
        if (core.evidence.get("lean") or {}).get("repeated"):
            decision = decision.model_copy(update={"clarification_question": core.facts[0].question[:300]})
    return decision.model_copy(update={"core": core})


def _same_question(one: str, other: str) -> bool:
    """The same question in other words, by code: at least 80% of the content words shared (Jaccard), or equal text."""
    import re as _re

    from ..interpretation.task_answers import fold

    words = [set(_re.findall(r"[a-z0-9]{3,}", fold(text))) for text in (one, other)]
    if not all(words):
        return fold(one) == fold(other)
    return len(words[0] & words[1]) / len(words[0] | words[1]) >= 0.8


def _repeated(core, task_state):
    """Phase 7.2 (2026-12-01): a lean question this task already asked.

    Answered before (a bound fact): it is not asked again; the reply quotes the answer and asks only whether it
    changed or what is still unclear. Asked and still open: asked once more, saying so. The third round stays the
    exhausted note (`clarification_rounds`). The model's question is kept in the evidence."""
    from ..contracts.task_state import TaskState

    if task_state is None or not core.facts:
        return core
    state = TaskState.model_validate(task_state) if isinstance(task_state, dict) else task_state
    question = core.facts[0].question
    answered = next((fact for fact in reversed(state.facts)
                     if fact.status == "known" and _same_question(fact.question, question)), None)
    lean = dict(core.evidence.get("lean") or {})
    if answered is not None:
        text = (f'You already answered this: "{answered.answer_quote}" (to: {answered.question}). If that has changed, '
                "say what it is now; otherwise tell me what is still unclear. Nothing runs until then.")
        lean.update(repeated="answered", model_question=question, question=text, reply=text)
    elif any(_same_question(item.question, question) for item in [*state.pending, *state.asked]):
        text = f"I asked this before and could not find the answer in your reply: {question}"
        lean.update(repeated="open", model_question=question, question=text, reply=text)
    else:
        return core
    facts = [core.facts[0].model_copy(update={"question": text}), *core.facts[1:]]
    return core.model_copy(update={"facts": facts, "evidence": {**core.evidence, "lean": lean}})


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


def _normalization_needs(context, state: dict, task: str, steps: list[str], usage, *, chained: bool = False):
    """(record, usage) for a plan with a normalization whose method the request does not name (2026-11-30, user: the
    method follows the description, all five usable): the old path's need reader (one strict call; only quotes found
    in the request are kept) says which corrections the request states, and `methods_for_needs` maps them (gene
    length -> FPKM, groups -> SNAIL, same distribution -> quantile, depth -> RLE or TMM, asked). None when nothing
    is to read, the call is not configured or it failed: SNAIL stays the default."""
    from ..normalization_request import method_named, methods_for_needs
    from .normalization_need_call import invoke_need_reader

    if "NORMALIZE-EXPRESSION" not in steps or method_named(task) or chained:
        return None
    if re.search(r"NORMALIZE-EXPRESSION\.normalization_method=", task):  # a chain already carries it
        return None
    read, usage, _ = invoke_need_reader(context, state, task, usage, list(state.get("budget_warnings") or []))
    if read is None or not read[1]:
        return None
    candidates = methods_for_needs(read[1])
    return {"needs": [need.model_dump() for need in read[1]], "quotes": [need.text_span for need in read[1]],
            "candidates": candidates, "method": candidates[0] if len(candidates) == 1 else None}, usage


UNREAD = ("The model could not read your request just now ({error}), so nothing was chosen or run. Please send it "
          "again.")


def _final_failure(error: Exception) -> bool:
    """A failure a second call cannot fix (2026-12-12): the day's free quota is spent, or the model is gone. The person
    is told at once, with the choice of another model, instead of after a second identical refusal."""
    text = str(error)
    return "free-models-per-day" in text or type(error).__name__ == "NotFoundError"


def _unread(context, state: dict, requirements, error: Exception) -> dict:
    """Repair 4.1 (2026-11-30): a lean call that failed twice answers as such. Before, the older routing path answered
    the turn instead -- another decision system, which routes all fifteen workflows (local traces: 5 of 114 lean calls,
    all provider rate limits)."""
    from ..contracts import TaskDecision
    from ..contracts.core_decision import CoreDecision
    from .context import record_event

    text = UNREAD.format(error=type(error).__name__)
    core = CoreDecision(kind="UNCHECKED", basis="lean", evidence={"lean": {"reply": text, "unread": True}})
    decision = TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.0,
                            intent_type="answer_question", reason="The model could not read the request.", core=core)
    record_event(context, state, "core.decision", "classify", core.model_dump(mode="json"))
    return {"decision": decision.model_dump(), "request_requirements": requirements.model_dump(mode="json"),
            "workflow_continuation": None, "token_usage": state.get("token_usage"),
            "budget_warnings": state.get("budget_warnings") or [], "semantic_goal": {}, "requested_outcome": None,
            "outcome_hypotheses": [], "capability_match": {}, "study_purpose": None}


def _ledger_known(context, user_task: str) -> dict:
    """What the research ledger holds for files the request names (phase 7.5); nothing when memory is off."""
    from ..memory.ledger import known_organism
    from ..switches import on

    if not on("NETZOO_MEMORY") or not getattr(context, "profile_id", None):
        return {}
    organism = known_organism(context.profile_id, user_task)
    return {"organism": organism} if organism else {}


def classify_lean(context, state: dict, user_task: str) -> dict:
    """The classify node's result from the lean decider. A call that fails is tried once more after a short wait, and
    a second failure answers that the request could not be read (repair 4.1): the older path never answers for it."""
    from .. import lean
    from ..interpretation.request_requirements import read_request_requirements
    from ..lean import stated_settings
    from ..lean.brief import conversation_brief
    from ..llm import latest_user_message
    from ..provider_config import llm_base_url
    from .context import record_event

    requirements = read_request_requirements(latest_user_message(state["messages"]))
    model = context.router_model_name
    started = time.time()
    steps, position = chain_steps(state, user_task)
    if steps:  # R18: the step the chain offers next, accepted; no model reads it again
        found, cost = lean.LeanDecision(kind="DO", steps=steps, rules=["R18: chain step accepted"]), 0.0
        raw = {"settings": stated_settings.read(user_task, steps),  # the settings the chain carries, in its words
               **({"chain_step": position} if position else {})}
    else:
        found = failure = None
        for attempt in (1, 2):
            try:
                found, raw, cost = lean.decide(
                    user_task, _client(context), model,
                    max(getattr(context, "router_max_tokens", 0) or 0, lean_max_tokens(model)),
                    usage_extra="openrouter.ai" in llm_base_url(), plan_details=False,
                    asked_steps=_asked_steps(state.get("task_state")),
                    brief=conversation_brief(state.get("task_state")),  # phase 7.1
                    known=_ledger_known(context, user_task))  # phase 7.5
                break
            except Exception as error:  # noqa: BLE001 - recorded; tried once more, then answered as unread
                failure = error
                record_event(context, state, "lean.failed", "classify", {
                    "model": model, "attempt": attempt, "error": f"{type(error).__name__}: {error}"[:300],
                    "seconds": round(time.time() - started, 2)})
                if _final_failure(error):
                    break
                if attempt == 1:
                    time.sleep(getattr(context, "lean_retry_seconds", 3.0))
        if found is None:
            return _unread(context, state, requirements, failure)
        if found.kind == "DO":  # 2026-11-28: settings the words state are read by code too, not only by the model
            raw = {**raw, "settings": stated_settings.merged(raw.get("settings"),
                                                             stated_settings.read(user_task, found.steps))}
    usage = _usage(state, found.calls, context)
    if found.kind == "DO" and (chosen := _normalization_needs(context, state, user_task, found.steps, usage,
                                                              chained=bool(steps))):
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
        "token_usage": usage.model_dump(),
        "budget_warnings": state.get("budget_warnings") or [],
        "semantic_goal": {},
        "requested_outcome": None,
        "outcome_hypotheses": [],
        "capability_match": {},
        "study_purpose": None,
    }
