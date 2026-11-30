"""The Jev guard (docs/research-log/jev-shadow-2026-10-27/PLAN-FRESH.md). Off by default: NETZOO_JEV_GUARD=shadow
records what it would do, =on applies it.

TypeSafe's Jev decision model reads the request and the registry only -- never the reading or the call -- and picks
one of the four kinds. After the contract veto, a confident Jev CLARIFY or ASK may turn a DO or DECLINE into that
question; nothing else changes. An ASK needs the sentence where the user says they are unsure, picked by Jev from the
request's own sentences (code-cut, so the quote is verbatim); without one the call is left as it came. Jev never makes
a DO or a DECLINE, never picks a workflow and writes no reason. A call that fails leaves the core unchanged.
"""

from __future__ import annotations

import re
from concurrent.futures import Future, ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import yaml

from ..contracts.core_decision import CoreDecision, DeclinedPart, FactQuestion
from ..interpretation.ask_facts import CONFIRM_UNPLACED, REASK, YES_OR_NO
from ..jev_client import decide
from .context import record_event

__all__ = ["ABOUT_LINES", "KIND_CRITERIA", "apply_jev_guard", "guarded_core", "jev_mode", "request_sentences",
           "start_jev"]

THRESHOLD = 0.7
TIMEOUT = 20
WORKFLOWS = Path(__file__).resolve().parents[3] / "workflows"

KIND_INSTRUCTIONS = (
    "Decide what this network-analysis assistant should do with the user's request on its first turn. "
    "It can only run the registered workflows listed in the state. Pick the kind of reply."
)
# The shadow round's wording (jev-shadow-2026-10-27/jev_call.py), unchanged: spec 2026-10-15 section 3.
KIND_CRITERIA = {
    "DO": "The user names the result they want, a registered workflow can produce it as asked, and nothing the "
          "user is unsure about would change that verdict. Unstated settings or files are fine: later input "
          "checks handle them.",
    "ASK": "The wanted result is clear, but one specific unknown would change the verdict (for example which of "
           "two named results they want, whether a file is the right kind, or a count or setting the user says "
           "they are unsure of). Ask only about an unknown the user shows uncertainty about or that decides "
           "whether a workflow can do it.",
    "CLARIFY": "The user does not say what result they want: only a topic or purpose (understand regulation, do "
               "some network analysis, see what we find), or they name workflows without saying the goal. The "
               "goal must be clarified before choosing a workflow.",
    "DECLINE": "The wanted result is clear but cannot be done as asked: no registered workflow produces it, or "
               "the request needs something a workflow's declared inputs, controls or ranges rule out.",
}
SENTENCE_INSTRUCTIONS = (
    "Pick the sentence of the user's request where the user says they are unsure of a fact about their data or "
    "setup that decides whether the request can be done, or which workflow does it. Pick none when no sentence "
    "does."
)
ABOUT_INSTRUCTIONS = "What kind of fact is the user unsure of in that sentence?"
ABOUT_CRITERIA = {
    "which_file": "which of two files, exports or tables they have",
    "data_property": "a property of their data (how values were transformed, value type, sample origin, call origin)",
    "count": "a count such as samples, features or layers",
    "input_exists": "whether an input the result needs exists or was made",
    "which_result": "which of two named results they want",
}
ABOUT_LINES = {
    "which_file": "Which of the files do you have?",
    "data_property": "What is the case for your data on this point?",
    "count": "What is the number?",
    "input_exists": "Do you have this input?",
    "which_result": "Which result do you want?",
}
_KINDS = ("DO", "DECLINE")
_QUESTIONS = ("ASK", "CLARIFY")
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="jev")


def jev_mode() -> str:
    from ..switches import value

    return value("NETZOO_JEV_GUARD")


@lru_cache(maxsize=1)
def registry_text() -> str:
    lines = []
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        cap = spec.get("output_capability") or {}
        controls = []
        for control in spec.get("controls") or []:
            bits = [control["name"], control.get("type", "")]
            if control.get("allowed_values"):
                bits.append("one of " + "/".join(map(str, control["allowed_values"])))
            if control.get("minimum") is not None or control.get("maximum") is not None:
                bits.append(f"range {control.get('minimum')}..{control.get('maximum')}")
            controls.append(" ".join(bit for bit in bits if bit))
        regulators = ("; regulators " + ", ".join(cap["regulator_types"])) if cap.get("regulator_types") else ""
        lines.append(
            f"- {spec['workflow']}: {spec['description'].strip()} Produces {cap.get('artifact_type')} "
            f"({', '.join(cap.get('granularities') or [])}{regulators}). "
            f"Required inputs: {', '.join(spec.get('required_inputs') or [])}. "
            f"Controls: {'; '.join(controls) or 'none'}.")
    return "\n".join(lines + _preparation_lines())


def _defaults(action: str, skip: tuple[str, ...] = ()) -> str:
    from workflow_registry import ACTION_DEFINITIONS

    found = []
    for name, value in ACTION_DEFINITIONS[action].executor_defaults.items():
        if name in skip:
            continue
        found.append(f"{name} default {value}" if value not in ("", [], None) else name)
    return "; ".join(found) or "none"


def _workflow_names(actions) -> str:
    from workflow_registry import ACTION_DEFINITIONS

    return ", ".join(sorted(ACTION_DEFINITIONS[action].workflow for action in actions))


def _preparation_lines() -> list[str]:
    """jev-guard-tools 2026-11-19: SPONGE and SNAIL are preparation steps with no workflow YAML, so the registry above
    never listed them, and Jev read requests for them as DECLINE (dev bank r1: D017 1.00, D008 0.91, D022 0.89, D012
    0.83). Their lines use the words the run paths already give the user (`prior_request`, `normalization_request`)."""
    from workflow_registry import ACTION_DEFINITIONS

    from ..normalization_request import CHAINABLE_ACTIONS, METHOD_OPTION_LINES
    from ..prior_request import PRIOR_CONSUMERS

    sponge = ACTION_DEFINITIONS["build_priors"]
    normalize = ACTION_DEFINITIONS["normalize_expression"]
    methods = "/".join(METHOD_OPTION_LINES)
    return [
        "- SPONGE (a preparation step, not a network workflow): builds the two prior files a regulatory network "
        "starts from, for human genes only (hg38, hg19 or T2T-CHM13) -- a TF motif prior, by scanning JASPAR binding "
        "sites in gene promoters, and a TF PPI prior, from the STRING interactions between the selected TFs. It needs "
        "internet access to JASPAR, Ensembl, NCBI, UniProt and STRING while it runs. Its priors are inputs that "
        f"{_workflow_names(PRIOR_CONSUMERS)} read. Produces a motif prior file and a PPI prior file. "
        f"Required inputs: {', '.join(sponge.required_inputs)}. Controls: {_defaults('build_priors')}.",
        "- NORMALIZE-EXPRESSION (SNAIL, RLE, TMM, quantile or FPKM; a preparation step, not a network workflow): "
        "normalizes an expression matrix between samples -- "
        + "; ".join(METHOD_OPTION_LINES.values())
        + f". It writes a normalized expression matrix that {_workflow_names(CHAINABLE_ACTIONS)} can then read. "
        f"Required inputs: {', '.join(normalize.required_inputs)}. "
        f"Controls: normalization_method one of {methods} (default snail); "
        f"{_defaults('normalize_expression', skip=('normalization_method',))}.",
        dimension_reduction_line(),
    ]


def dimension_reduction_line() -> str:
    """2026-11-30 (user): PCA, t-SNE or UMAP on any numeric table -- an analysis step, alone or after a step whose
    output is a table (SNAIL's matrix, LIONESS-PANDA's or SCORPION's networks, PORCUPINE's pathway scores)."""
    from workflow_registry import ACTION_DEFINITIONS

    step = ACTION_DEFINITIONS["reduce_dimensions"]
    return ("- DIMENSION-REDUCTION (PCA, t-SNE or UMAP; an analysis of any numeric table, not a network workflow): "
            "places the samples of a table (an expression matrix, sample-specific networks, pathway scores or any "
            "other numeric table) in two or a few dimensions, to see which samples are alike -- PCA (principal "
            "components, with the variance each explains), t-SNE or UMAP (neighbourhood embeddings). It can run alone "
            "or after a step whose output is such a table. Produces a coordinates table and a scatter plot, coloured by "
            f"group when a groups file is given. Required inputs: {', '.join(step.required_inputs)}. Controls: "
            "reduction_method pca (default), tsne or umap; n_components default 2; observations auto (samples are the "
            "columns or the rows); perplexity (t-SNE); n_neighbors (UMAP); scale_data default False; seed default 0; "
            "groups_file.")


def request_sentences(task: str) -> list[str]:
    """The request's sentences, verbatim (a quote is always the user's own words)."""
    return [part.strip() for part in re.split(r"(?<=[.?!])\s+", task.strip()) if len(part.strip()) >= 8]


def _decide(state: str, questions: dict) -> dict:
    return decide(state, questions, timeout=TIMEOUT)


def _read(task: str) -> dict:
    """Jev's kind, and -- when it says ASK -- the sentence and the kind of fact. Raises on any failure."""
    state = f"Registered workflows:\n{registry_text()}\n\nUser request (first turn):\n{task}"
    out = _decide(state, {"kind": {"type": "choice", "instructions": KIND_INSTRUCTIONS, "criteria": KIND_CRITERIA}})
    kind = out["answers"]["kind"]
    read = {"model": out.get("model"), "kind": kind["choice"], "confidence": kind["confidence"],
            "probabilities": kind.get("probabilities"), "cost": (out.get("usage") or {}).get("cost", 0)}
    sentences = request_sentences(task)
    if kind["choice"] == "ASK" and sentences:
        options = {f"s{i}": text for i, text in enumerate(sentences, 1)} | {"none": "no sentence says this"}
        fact = _decide(state, {
            "sentence": {"type": "choice", "instructions": SENTENCE_INSTRUCTIONS, "criteria": options},
            "about": {"type": "choice", "instructions": ABOUT_INSTRUCTIONS, "criteria": ABOUT_CRITERIA}})
        sentence, about = fact["answers"]["sentence"], fact["answers"]["about"]
        read |= {"sentence": options.get(sentence["choice"]) if sentence["choice"] != "none" else None,
                 "sentence_confidence": sentence["confidence"], "about": about["choice"],
                 "cost": read["cost"] + (fact.get("usage") or {}).get("cost", 0)}
    return read


def start_jev(task: str) -> Future | None:
    """Jev's read of the request, started in the background (it needs only the text); None when the guard is off."""
    return None if jev_mode() == "off" else _POOL.submit(_read, task)


CONTRACT_INSTRUCTIONS = (
    "The user is unsure of the fact in the quoted sentence. Pick the line of the workflow contracts that states what "
    "that fact must be for the workflow to do the request. Pick none when no line does."
)
ANSWER_INSTRUCTIONS = (
    "The assistant asked the user to settle the uncertain point in their sentence. Given the contract line and the "
    "user's answer, decide whether the answer means their data meets what the contract line requires."
)
ANSWER_CRITERIA = {
    "meets": "The answer says the fact is as the contract line needs: the workflow can take it.",
    "fails": "The answer says the fact is not as the contract line needs: the input is missing, is of another kind, "
             "or is ruled out by the line.",
    "unclear": "The answer does not settle the point: it restates the request, hedges, or answers something else.",
}


@lru_cache(maxsize=32)
def contract_lines(workflows: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """(workflow, line) for each sentence of the workflows' handoff contracts and each input check, verbatim."""
    found = []
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        if spec["workflow"] not in workflows:
            continue
        handoff = " ".join(((spec.get("output_capability") or {}).get("handoff_contract") or "").split())
        found += [(spec["workflow"], line) for line in re.split(r"(?<=\.)\s+", handoff) if len(line) >= 20]
        found += [(spec["workflow"], check["text"].strip()) for check in spec.get("input_checks") or []
                  if check.get("text")]
    return tuple(dict.fromkeys(found))


def pick_contract(task: str, sentence: str, workflows) -> dict:
    """The contract line the unsure sentence depends on (None when Jev picks none or is unsure)."""
    lines = contract_lines(tuple(workflows))
    if not lines:
        return {"contract": None}
    options = {f"c{i}": f"{name}: {line}" for i, (name, line) in enumerate(lines, 1)} | {"none": "no line states it"}
    state = f"User request:\n{task}\n\nThe sentence the user is unsure about:\n{sentence}"
    out = _decide(state, {"contract": {"type": "choice", "instructions": CONTRACT_INSTRUCTIONS, "criteria": options}})
    answer = out["answers"]["contract"]
    index = None if answer["choice"] == "none" else int(answer["choice"][1:]) - 1
    picked = lines[index] if index is not None and answer["confidence"] >= THRESHOLD else None
    return {"contract": picked[1] if picked else None, "contract_workflow": picked[0] if picked else None,
            "contract_confidence": answer["confidence"], "cost": (out.get("usage") or {}).get("cost", 0)}


def judge_answer(contract: str, sentence: str, question: str, answer: str) -> dict:
    """Jev's reading of the user's answer against the contract line: meets, fails or unclear, with its confidence."""
    state = (f"Contract line:\n{contract}\n\nThe user's uncertain sentence:\n{sentence}\n\n"
             f"The assistant's question:\n{question}\n\nThe user's answer:\n{answer}")
    out = _decide(state, {"answer": {"type": "choice", "instructions": ANSWER_INSTRUCTIONS,
                                     "criteria": ANSWER_CRITERIA}})
    judged = out["answers"]["answer"]
    return {"answer": judged["choice"], "confidence": judged["confidence"],
            "cost": (out.get("usage") or {}).get("cost", 0)}


CONDITION_INSTRUCTIONS = (
    "Does the user's request state a fact about their data, inputs, sizes or settings that this contract line of a "
    "workflow rules out?"
)
CONDITION_CRITERIA = {
    "violates": "The request states a fact (about the data, inputs, sizes or settings) that this line rules out.",
    "meets": "The request states facts that satisfy this line.",
    "not_stated": "The request says nothing this line decides, or only asks a question about it.",
}
BREAKING_INSTRUCTIONS = "Pick the sentence of the user's request that states the fact this contract line rules out."


@lru_cache(maxsize=32)
def condition_lines(workflows: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """CONDITIONS.md: (workflow, line) the request may break -- the contract lines and each incompatible input."""
    found = list(contract_lines(workflows))
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        if spec["workflow"] in workflows:
            found += [(spec["workflow"], f"{spec['workflow']} incompatible_input_artifacts: {artifact}")
                      for artifact in (spec.get("output_capability") or {}).get("incompatible_input_artifacts") or []]
    return tuple(dict.fromkeys(found))


def check_conditions(task: str, workflows) -> dict:
    """Jev's read of each condition line against the request, and -- for the first confidently violated one -- the
    sentence that states the breaking fact. `violated` is None when nothing is."""
    lines = condition_lines(tuple(workflows))
    if not lines:
        return {"violated": None, "lines": 0}
    questions = {f"c{i}": {"type": "choice", "instructions": f"{CONDITION_INSTRUCTIONS}\nLine: {name}: {line}",
                           "criteria": CONDITION_CRITERIA} for i, (name, line) in enumerate(lines, 1)}
    out = _decide(f"User request:\n{task}", questions)
    cost = (out.get("usage") or {}).get("cost", 0)
    read = {key: (answer["choice"], answer["confidence"]) for key, answer in out["answers"].items()}
    broken = sorted((key for key, (choice, conf) in read.items() if choice == "violates" and conf >= THRESHOLD),
                    key=lambda key: -read[key][1])
    result = {"violated": None, "lines": len(lines), "read": read, "cost": cost}
    sentences = request_sentences(task)
    if broken and sentences:
        name, line = lines[int(broken[0][1:]) - 1]
        options = {f"s{i}": text for i, text in enumerate(sentences, 1)} | {"none": "no sentence states it"}
        picked = _decide(f"User request:\n{task}\n\nContract line:\n{name}: {line}", {"sentence": {
            "type": "choice", "instructions": BREAKING_INSTRUCTIONS, "criteria": options}})
        answer = picked["answers"]["sentence"]
        result["cost"] = cost + (picked.get("usage") or {}).get("cost", 0)
        if answer["choice"] != "none" and answer["confidence"] >= THRESHOLD:
            result |= {"violated": line, "workflow": name, "sentence": options[answer["choice"]],
                       "confidence": read[broken[0]][1], "sentence_confidence": answer["confidence"]}
        else:
            result |= {"unplaced": line, "sentence_confidence": answer["confidence"]}
    return result


DATA_INSTRUCTIONS = "Which kind of data does the user say the analysis should be built from?"
DATA_CRITERIA = {
    "expression_matrix": "a gene-by-sample expression table (counts, TPM, microarray intensities)",
    "coexpression_network": "a gene-by-gene co-expression or correlation matrix, including a COBRA adjusted one",
    "mutation_matrix": "somatic mutation calls per sample (binary or counts per gene)",
    "regulatory_network": "an inferred TF-to-gene network or its edge list",
    "measurement_dataset": "another omics measurement table: proteomics, metabolomics, methylation and the like",
    "several": "more than one of these kinds as the main data",
    "not_stated": "the request does not say what data the analysis is built from",
}
SAME_INSTRUCTIONS = "Does the user say the two data layers were measured on the same samples (the same individuals)?"
SAME_CRITERIA = {"yes": "the user says or makes clear they are the same samples",
                 "no": "the user says or makes clear they come from different samples or individuals",
                 "not_stated": "the request does not say"}
SAME_SAMPLE_LINE = "Layer 2 is reordered to layer 1 only after exact sample-ID set equality is proven."
_PAIRED = ("DRAGON", "LIONESS-DRAGON")


@lru_cache(maxsize=1)
def _typed_contracts() -> dict:
    out = {}
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        cap = spec.get("output_capability") or {}
        refuses = {check["limit"].split(":", 1)[1]: check["text"].strip() for check in spec.get("input_checks") or []
                   if str(check.get("limit", "")).startswith("refuses_input:")}  # the check's own words (RESULTS-J2.md)
        out[spec["workflow"]] = {"incompatible": set(cap.get("incompatible_input_artifacts") or []), "refuses": refuses,
                                 "accepted": list(cap.get("input_artifacts") or [])}
    return out


def ruled_out(workflow: str, data: tuple[str, float], same: tuple[str, float] | None) -> str | None:
    """CONDITIONS-TYPED.md: the typed contract field that rules the workflow out for the read data, else None."""
    typed = _typed_contracts().get(workflow) or {}
    kind, conf = data
    if conf >= THRESHOLD and kind in typed.get("incompatible", ()):
        return f"{workflow} incompatible_input_artifacts: {kind}"
    if conf >= THRESHOLD and kind == "coexpression_network" and "coexpression_matrix" in typed.get("refuses", {}):
        return typed["refuses"]["coexpression_matrix"]  # j2 Q48: the field key was misread; the check's text is not
    if workflow in _PAIRED and same is not None and same[0] == "no" and same[1] >= THRESHOLD:
        return SAME_SAMPLE_LINE
    # PLAN-J2.md step 1'': a single kind of data none of the workflow's declared input artifacts is
    accepted = typed.get("accepted") or []
    if conf >= THRESHOLD and kind in DATA_CRITERIA and kind not in ("several", "not_stated") and accepted \
            and kind not in accepted:
        return f"{workflow} input_artifacts: {', '.join(accepted)}"
    return None


def check_typed_data(task: str, workflows) -> dict:
    """Jev's typed read of the user's data, and the call's workflows it rules out; `violated` when it rules out all of
    them and a sentence states it."""
    questions = {"data": {"type": "choice", "instructions": DATA_INSTRUCTIONS, "criteria": DATA_CRITERIA}}
    if any(name in _PAIRED for name in workflows):
        questions["same_samples"] = {"type": "choice", "instructions": SAME_INSTRUCTIONS, "criteria": SAME_CRITERIA}
    out = _decide(f"User request:\n{task}", questions)
    answers = out["answers"]
    data = (answers["data"]["choice"], answers["data"]["confidence"])
    same = (answers["same_samples"]["choice"], answers["same_samples"]["confidence"]) if "same_samples" in answers \
        else None
    reasons = {name: ruled_out(name, data, same) for name in workflows}
    result = {"violated": None, "data": data, "same_samples": same, "ruled_out": reasons,
              "cost": (out.get("usage") or {}).get("cost", 0)}
    ruled_by = {name: "data" for name, reason in reasons.items() if reason}
    for name in workflows:  # 2026-11-06: a named producer's registered output is the data's type; a read disagreeing
        if reasons[name] and reasons[name] != SAME_SAMPLE_LINE and _registry_input(task, name):  # with it is no rule-out
            reasons[name], result["registry_veto"] = None, {name: sorted(_registry_input(task, name))}
            ruled_by.pop(name, None)
    result["ruled_by"] = ruled_by
    sentences = request_sentences(task)
    if workflows and all(reasons.values()) and sentences:
        name, line = workflows[0], reasons[workflows[0]]
        result["ruled_kind"] = (result.get("has") if ruled_by.get(name) == "has" else data)[0]  # the confirm's kind
        options = {f"s{i}": text for i, text in enumerate(sentences, 1)} | {"none": "no sentence states it"}
        picked = _decide(f"User request:\n{task}\n\nContract:\n{line}", {"sentence": {
            "type": "choice", "instructions": BREAKING_INSTRUCTIONS, "criteria": options}})
        answer = picked["answers"]["sentence"]
        result["cost"] += (picked.get("usage") or {}).get("cost", 0)
        if answer["choice"] != "none" and answer["confidence"] >= THRESHOLD:
            result |= {"violated": line, "workflow": name, "sentence": options[answer["choice"]]}
        else:
            result |= {"unplaced": line, "workflow": name}
    return result


RESULT_INSTRUCTIONS = (
    "Which result does the user ask for? Each option is one registered workflow's result; pick the one whose result is "
    "what the user wants to get, even if they do not name the workflow."
)
RESULT_NONE = {"none_registered": "the user asks for a concrete result that none of these workflows produce",
               "not_named": "the user names no concrete result (only a topic, a purpose, or what they could do)"}


@lru_cache(maxsize=1)
def result_menu() -> dict[str, str]:
    """RESULTS.md (steps 2/4): one option per workflow, generated from its contract's output capability.

    jev-menu-2026-10-28: with the contract's produced artifacts too (j5 W45: GIRAFFE's TF-by-sample activity was its
    `tf_activity_matrix`, absent from the option, and Jev picked LIONESS-PANDA)."""
    menu = {}
    for path in sorted(WORKFLOWS.glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        cap = spec.get("output_capability") or {}
        regulators = f"; regulators {', '.join(cap['regulator_types'])}" if cap.get("regulator_types") else ""
        produced = f" Produces: {', '.join(cap['produced_artifacts'])}." if cap.get("produced_artifacts") else ""
        menu[spec["workflow"]] = (f"{spec['description'].strip()} Result: {cap.get('artifact_type')} "
                                  f"({', '.join(cap.get('granularities') or [])}{regulators}).{produced}")
    return menu | RESULT_NONE


def check_result(task: str) -> dict:
    """Jev's pick of the registered result the request asks for (a workflow name, or one of RESULT_NONE)."""
    out = _decide(f"User request:\n{task}", {"result": {"type": "choice", "instructions": RESULT_INSTRUCTIONS,
                                                         "criteria": result_menu()}})
    answer = out["answers"]["result"]
    return {"result": answer["choice"], "confidence": answer["confidence"],
            "cost": (out.get("usage") or {}).get("cost", 0)}


def _registry_input(task: str, workflow: str) -> set[str]:
    """Input artifacts the request gives *workflow* by naming the registered workflow that produced them."""
    from workflow_registry import ACTION_DEFINITIONS
    from ..routing.named_labels import named_input_artifacts

    action = next((a for a, d in ACTION_DEFINITIONS.items() if d.workflow == workflow and a.startswith("run_")), None)
    return named_input_artifacts(task, action) if action else set()


def condition_question(typed: dict, line: str) -> str | None:
    """FIXES.md A: the confirm for a violation no sentence states -- the typed fact itself, in the closed menu's words."""
    if line == SAME_SAMPLE_LINE:
        return f"{CONFIRM_UNPLACED}were the two data layers measured on different samples or individuals?{YES_OR_NO}"
    kind = typed.get("ruled_kind") or (typed.get("data") or ("",))[0]  # has-incompatible: the read that ruled out
    if not DATA_CRITERIA.get(kind):  # nothing specific to confirm: no question with a blank statement
        return None
    return f"{CONFIRM_UNPLACED}is the data you will use {DATA_CRITERIA[kind]}?{YES_OR_NO}"


def own_words(sentence: str) -> str:
    """A Jev sentence without the task text's "User follow-up:" label (reply-states-data-2026-11-18: the confirm
    showed 'You wrote: "User follow-up: She meant ..."')."""
    from ..interpretation.task_answers import follow_up_reply

    return follow_up_reply(sentence or "")


def answers_a_question(task_state) -> bool:
    """This turn is the user's reply to a question the task asked: one still waiting, or one bound this turn."""
    state = task_state or {}
    return (any(item.get("status", "asked") == "asked" for item in state.get("pending") or [])
            or any(item.get("turn") == state.get("turns") for item in state.get("facts") or []))


HEDGED = re.compile(r"\?|\b(?:not sure|unsure|can'?t remember|cannot remember|don'?t know|do not know|can'?t tell|"
                    r"cannot tell|whether|either|maybe|might|perhaps|probably|i think|i believe|wonder)\b", re.IGNORECASE)


def stated_violation_core(core: CoreDecision, typed: dict, reply: str, task_state,
                          request: str = "") -> tuple[CoreDecision, str]:
    """A data fact the user stated plainly is not confirmed back to them: when that data is what the typed contract
    field rules out, DECLINE now with the user's own words and the contract line, instead of a yes/no confirm.

    - reply-states-data-2026-11-18: the user's reply to the task's own question states it (j11 C08 x4, S35 x2, J20:
      the confirm got the same sentence back, which binds no yes/no, and the task ended asking) -> "You answered".
    - repeat-questions-2026-11-18: the request itself states it, with no hedge ("the only data we have is a somatic
      mutation matrix", r1/r2 B2; every recorded turn-1 confirm with a label was gold DECLINE, 23 items) -> "You wrote".

    Only on a DO, only a placed violation, only with a confident typed read; a hedged or unplaced one still gets the
    confirm (`conditioned_core`)."""
    if core.kind != "DO" or not typed.get("violated"):
        return core, "not_stated"
    from ..interpretation.task_answers import fold

    sentence, words = own_words(typed.get("sentence", "")), reply.strip()
    in_reply = bool(sentence and words and answers_a_question(task_state) and fold(sentence) in fold(words))
    as_written = bool(sentence and request and fold(sentence) in fold(request) and not HEDGED.search(sentence))
    if not (in_reply or as_written):
        return core, "not_stated"
    read = typed.get("same_samples") if typed["violated"] == SAME_SAMPLE_LINE else typed.get("data")
    confidence = float((read or (None, 0.0))[1] or 0.0)
    if confidence < THRESHOLD:
        return core, "unsure_read"
    workflow = typed.get("workflow") or core.workflows[0]
    question = {"user_quote": "", "workflows": [workflow],
                "labels": {"contract": typed["violated"], "workflow": workflow}}
    if in_reply:
        after, action = answered_core(core, question, words, {"answer": "fails", "confidence": confidence,
                                                             "by": "reply_states"})
        return after, ("declined_from_reply" if action == "declined" else action)
    from ..interpretation.ask_facts import contract_clause

    line = (f'You wrote "{sentence.rstrip(". ")}". {contract_clause(workflow, typed["violated"])}. '
            f"So {workflow} cannot do this as you asked.")
    evidence = {**core.evidence, "jev_stated": {"kind_before": core.kind, "basis_before": core.basis,
                                                "confidence": confidence, "sentence": sentence}}
    return CoreDecision(kind="DECLINE", basis="jev_stated", evidence=evidence,
                        declined=[DeclinedPart(quote=sentence, reasons=[line], line=line)]), "declined_as_stated"


def condition_asked(task_state) -> bool:
    """FIXES.md A: a task asks its data confirm at most once."""
    return any(item.get("what") == "jev:condition"
               for key in ("pending", "facts") for item in (task_state or {}).get(key) or [])


def conditioned_core(core: CoreDecision, typed: dict, asked: set[str] = frozenset(),
                     already: bool = False) -> tuple[CoreDecision, str]:
    """PLAN-J2.md step 1'': a DO whose every workflow a typed contract field rules out for the user's stated data ->
    ASK `jev_condition`, a yes/no confirm quoting the field, and the user's sentence when Jev placed one (FIXES.md A:
    asked without one too). The pending question keeps the field as its contract line; a bound "yes" declines on the
    answer turn (FIXES.md B). Never a decline here."""
    if core.kind != "DO":
        return core, "not_do"
    line = typed.get("violated") or typed.get("unplaced")
    if not line:
        return core, "no_violation"
    sentence = own_words(typed.get("sentence", "")) if typed.get("violated") else ""
    if already or (sentence and (sentence in asked or typed.get("sentence") in asked)):
        return core, "already_asked"
    workflow = typed.get("workflow") or core.workflows[0]
    # 2026-11-06: the placed confirm showed only "could you confirm this about your data?" -- it now states the
    # condition, as the unplaced one does; the user's sentence stays the quote.
    question = condition_question(typed, line)
    if question is None:
        return core, "no_statement"
    fact = FactQuestion(question=question, user_quote=sentence,
                        workflows=[workflow, *(w for w in core.workflows if w != workflow)],
                        contract_quote=line, uncertainty="said_unknown", depends_on="jev:condition")
    evidence = {**core.evidence, "jev_condition": {"kind_before": core.kind, "basis_before": core.basis,
                                                   "data": typed.get("data"), "same_samples": typed.get("same_samples")}}
    return CoreDecision(kind="ASK", basis="jev_condition", facts=[fact], workflows=list(fact.workflows),
                        evidence=evidence), "ask"


def linked_already(task_state) -> bool:
    """LINKS.md: a task asks its result confirm at most once."""
    state = task_state or {}
    return any(str(item.get("what", "")).startswith("jev_link:")
               for key in ("pending", "facts") for item in state.get(key) or [])


def linked_core(core: CoreDecision, pick: dict) -> tuple[CoreDecision, str]:
    """LINKS.md step 4: a CLARIFY whose request Jev reads as one workflow's result -> ASK `jev_link`, a confirm of that
    result in its contract's words. Anything else leaves the call."""
    if core.kind != "CLARIFY":
        return core, "not_clarify"
    name = pick.get("result")
    if name not in result_menu() or name in RESULT_NONE or pick.get("confidence", 0) < THRESHOLD:
        return core, "no_pick"
    description = next(yaml.safe_load(path.read_text())["description"].strip()
                       for path in sorted(WORKFLOWS.glob("*.yaml")) if yaml.safe_load(path.read_text())["workflow"] == name)
    fact = FactQuestion(question=f"Did you mean {name}'s result?", workflows=[name], contract_quote=description,
                        depends_on=f"jev_link:{name}")
    evidence = {**core.evidence, "jev_link": {"kind_before": core.kind, "basis_before": core.basis, **pick}}
    return CoreDecision(kind="ASK", basis="jev_link", facts=[fact], workflows=[name], evidence=evidence), "link"


def asked_sentences(task_state) -> set[str]:
    """The sentences a Jev question already asked in this task (pending or answered): arm A J20/J48 asked one again
    after the user answered it, since an option-free answer is never bound."""
    state = task_state or {}
    # asked-history-2026-10-29: also a question a later round replaced unanswered -- except a data confirm, which
    # stays open (`pending_condition`).
    return {item.get("user_quote", "") for key in ("pending", "facts", "asked") for item in state.get(key) or []
            if str(item.get("what", "")).startswith("jev:")
            and not (key == "asked" and item.get("what") == "jev:condition")}


R1_UNSURE = "R1 the check did not read these words as the user being unsure"


def asked_doubts(task_state) -> list[str]:
    """The user words of every question this task asked (pending) or the user answered (facts), whatever asked it.

    jev-agent-once-2026-10-29: j6 X02's "yes" bound and `agreed_fact_core` asked the same doubt again. asked-doubts-
    2026-10-29 (lc1 X22): the doubt was asked and answered by a code-judged count question ("150 or 400?" -> "400",
    DECLINE with the verified limit), and the rule revived a fact-agent proposal on it, overriding the DECLINE."""
    state = task_state or {}
    # A CLARIFY's goal quote (source "goal") can hold most of the request, so it would block genuine doubts inside it.
    return [item.get("user_quote", "") for key in ("pending", "facts", "asked") for item in state.get(key) or []
            if item.get("user_quote") and item.get("source") != "goal"]


def agreed_fact_core(core: CoreDecision, read: dict, task: str, decision, policy,
                     asked: set[str] = frozenset(), agent_asked=()) -> tuple[CoreDecision, str]:
    """r1-jev-agreement-2026-10-28: a fact-agent question rejected only because the check did not read its words as a
    doubt is asked when Jev's ASK read picks the sentence holding those words (two readers agree on the doubt; Jev's
    kind confidence is not used). j5 W40: "I'm not sure whether the variant matrix ... somatic ... or germline" -- the
    check typed no doubt, R1 rejected the right question, Jev said ASK at 0.63, the call was DO SAMBAR.

    The proposal is re-checked by the fact check's own rules with Jev's sentence as an uncertain quote, so any other
    rule still rejects it. Asked as a fact-agent fact (basis `jev_agent`): its answer goes the normal way, never the
    guard's answer read."""
    if core.kind not in _KINDS:
        return core, "not_acting"
    sentence = read.get("sentence") if read.get("kind") == "ASK" else None
    found = getattr(decision, "fact_check", None)
    if not sentence or found is None or policy is None:
        return core, "no_sentence"
    from ..contracts.fact_check import FactProposals
    from ..interpretation.fact_check import _overlaps, kept_facts

    if sentence in asked or any(_overlaps(sentence, quote) for quote in agent_asked):
        return core, "already_asked"

    rejected = [item.proposal for item in found.rejected
                if item.rule == R1_UNSURE and _overlaps(item.proposal.get("user_quote", ""), sentence)]
    if not rejected:
        return core, "no_rejected_agreement"
    check = decision.capability_check
    widened = decision.model_copy(update={"capability_check": check.model_copy(update={
        "uncertain_quotes": [*(check.uncertain_quotes or []), sentence]})}) if check is not None else decision
    kept = kept_facts(task, FactProposals(facts=rejected), widened, policy).accepted
    if not kept:
        return core, "other_rule_rejects"
    evidence = {**core.evidence, "jev_agent": {"kind_before": core.kind, "basis_before": core.basis,
                                               "jev": read["kind"], "confidence": read["confidence"],
                                               "sentence": sentence}}
    return CoreDecision(kind="ASK", basis="jev_agent", facts=kept, workflows=list(kept[0].workflows),
                        evidence=evidence), "ask"


def guarded_core(core: CoreDecision, read: dict, clarify, asked: set[str] = frozenset()) -> tuple[CoreDecision, str]:
    """(the call after the guard, what it did). `clarify` builds the CLARIFY view when needed; `asked` holds the
    sentences already asked in this task, never asked again."""
    if core.kind not in _KINDS:
        return core, "not_acting"
    if read["kind"] not in _QUESTIONS or read["confidence"] < THRESHOLD:
        return core, "agrees_or_unsure"
    evidence = {**core.evidence, "jev_guard": {"kind_before": core.kind, "basis_before": core.basis,
                                               "jev": read["kind"], "confidence": read["confidence"]}}
    if read["kind"] == "CLARIFY":
        try:
            need = clarify()
        except Exception:  # noqa: BLE001 -- no view to show: the call stays as it came
            return core, "clarify_failed"
        return CoreDecision(kind="CLARIFY", basis="jev_goal", clarify=need, evidence=evidence), "clarify"
    sentence = read.get("sentence")
    if not sentence or read.get("sentence_confidence", 0) < THRESHOLD:
        return core, "no_sentence"
    if sentence in asked:
        return core, "already_asked"
    question = (f"Before I go ahead, could you settle this point you mentioned? "
                f"{ABOUT_LINES.get(read.get('about'), '')}").strip()
    fact = FactQuestion(question=question, user_quote=sentence, workflows=list(core.workflows),
                        uncertainty="said_unknown", depends_on=f"jev:{read.get('about') or ''}")
    return CoreDecision(kind="ASK", basis="jev_fact", facts=[fact], workflows=list(core.workflows),
                        evidence=evidence), "ask"


def asked_contract_question(task_state) -> dict | None:
    """The Jev question this task asked with a contract line, still waiting for its answer (ANSWERS.md)."""
    for item in (task_state or {}).get("pending") or []:
        if (str(item.get("what", "")).startswith("jev:") and item.get("what") != "jev:condition"  # FIXES.md B: in code
                and item.get("status", "asked") == "asked"
                and (item.get("labels") or {}).get("contract")):
            return item
    return None


CONFIRM_INSTRUCTIONS = (
    "The assistant asked the user to confirm a fact about their data, and the user replied. Does the reply confirm "
    "the fact as the question states it?"
)
CONFIRM_CRITERIA = {
    "yes": "The reply says the data really is as the question describes: it confirms the fact.",
    "no": "The reply says the data is not as the question describes.",
    "not_answer": "The reply does not settle it: it hedges, says they do not know, or is about something else.",
}


def judge_confirm(question: str, quote: str, contract: str, reply: str) -> dict:
    """jev-confirm-2026-10-28 layer 1: Jev's read of a reply the code did not bind, on a closed menu. Withdrawn
    offline (L1 6/22, L2, L3 failed); kept for the offline record only, not called on the live path."""
    state = (f"The assistant's question:\n{question}\n\n"
             + (f"The user's earlier sentence it quoted:\n{quote}\n\n" if quote else "")
             + f"Contract line:\n{contract}\n\nThe user's reply:\n{reply}")
    out = _decide(state, {"confirm": {"type": "choice", "instructions": CONFIRM_INSTRUCTIONS,
                                      "criteria": CONFIRM_CRITERIA}})
    judged = out["answers"]["confirm"]
    return {"answer": judged["choice"], "confidence": judged["confidence"],
            "cost": (out.get("usage") or {}).get("cost", 0)}


def pending_condition(task_state) -> dict | None:
    """The data confirm still waiting for an answer (not bound by the code this turn); asked-history-2026-10-29: also
    one a later round replaced unanswered -- an unsettled confirm never releases a DO (S35)."""
    state = task_state or {}
    for item in [*(state.get("pending") or []), *(state.get("asked") or [])]:
        if item.get("what") == "jev:condition" and item.get("status", "asked") == "asked" \
                and (item.get("labels") or {}).get("contract"):
            return item
    return None


def confirmed_core(core: CoreDecision, waiting: dict, reply: str, read: dict) -> tuple[CoreDecision, str]:
    """jev-confirm-2026-10-28: a confident `yes` declines (on a DO), a confident `no` leaves the call; anything else is
    unsettled, and an unsettled data confirm never releases a DO (layer 2): the same question is asked again."""
    sure = read.get("confidence", 0) >= THRESHOLD
    if sure and read.get("answer") == "yes":
        if core.kind != "DO":
            return core, "yes_not_on_do"
        return answered_core(core, waiting, reply, {"answer": "fails", "confidence": read["confidence"],
                                                    "by": "jev_confirm"})
    if sure and read.get("answer") == "no":
        return core, "answer_no"
    if core.kind != "DO":
        return core, "unsettled_not_do"
    question = waiting.get("question", "")
    fact = FactQuestion(question=question if question.startswith(REASK) else REASK + question,
                        user_quote=waiting.get("user_quote", ""), workflows=list(waiting.get("workflows") or []),
                        contract_quote=waiting["labels"]["contract"], uncertainty="said_unknown",
                        depends_on="jev:condition")
    evidence = {**core.evidence, "jev_confirm": {"kind_before": core.kind, "basis_before": core.basis, **read}}
    return CoreDecision(kind="ASK", basis="jev_condition", facts=[fact], workflows=list(fact.workflows),
                        evidence=evidence), "reask"


def condition_answer(task_state) -> dict | None:
    """FIXES.md B: the data confirm's answer bound in code this turn (`bind_answers`: yes or no), else None."""
    state = task_state or {}
    for item in state.get("facts") or []:
        if (item.get("what") == "jev:condition" and item.get("status", "known") == "known"
                and item.get("value") in ("yes", "no") and item.get("turn") == state.get("turns")
                and (item.get("labels") or {}).get("contract")):
            return item
    return None


def answered_core(core: CoreDecision, question: dict, answer: str, judged: dict) -> tuple[CoreDecision, str]:
    """ANSWERS.md: the user's answer fails the contract line the question quoted -> DECLINE of the asked workflow,
    its reason the two verbatim quotes. Only on a DO; anything else, or `meets` / `unclear`, leaves the call."""
    if core.kind != "DO":
        return core, "answer_not_on_do"
    if judged["answer"] != "fails" or judged["confidence"] < THRESHOLD:
        return core, f"answer_{judged['answer']}"
    from ..interpretation.ask_facts import contract_clause

    labels = question.get("labels") or {}
    workflow = labels.get("workflow") or (question.get("workflows") or ["the workflow"])[0]  # a bound fact has no list
    quote = question.get("user_quote", "").rstrip(". ")
    about = f' about "{quote}"' if quote else ""  # an unplaced confirm quotes no user sentence
    line = (f'You answered "{answer.strip()}"{about}. {contract_clause(workflow, labels["contract"])}. '
            f"So {workflow} cannot do this as you asked.")
    evidence = {**core.evidence, "jev_answer": {"kind_before": core.kind, "basis_before": core.basis, **judged}}
    return CoreDecision(kind="DECLINE", basis="jev_answer", evidence=evidence,
                        declined=[DeclinedPart(quote=answer.strip(), reasons=[line], line=line)]), "declined"


def confirmed_violation_core(core: CoreDecision, bound: dict) -> tuple[CoreDecision, str]:
    """A data confirm the user answered "yes": a DO declines with the confirmed contract line (FIXES.md B). confirmed-
    reason-2026-10-30: so does a turn already DECLINE `full_gap` -- its "couldn't match" reason is replaced by the
    verified line (j2 Q18 hi1: the user confirmed the expression matrix, the re-reading had lost the SAMBAR link). The
    kind never changes there; `kind_before` / `basis_before` keep the real call."""
    answer, judged = bound.get("answer_quote", ""), {"answer": "fails", "confidence": 1.0, "by": "code"}
    if core.kind != "DECLINE" or core.basis != "full_gap":
        return answered_core(core, bound, answer, judged)
    workflow = (bound.get("labels") or {}).get("workflow") or (bound.get("workflows") or [None])[0]
    if not workflow:
        return core, "answer_not_on_do"
    after, _action = answered_core(core.model_copy(update={"kind": "DO", "workflows": [workflow]}), bound, answer,
                                   judged)
    record = {**after.evidence.get("jev_answer", {}), "kind_before": core.kind, "basis_before": core.basis}
    return after.model_copy(update={"evidence": {**after.evidence, "jev_answer": record}}), "reason_confirmed"


def apply_jev_guard(context, state, decision, core: CoreDecision, user_task: str, pending: Future | None):
    """The call after the guard (shadow: the call as it came, with what the guard would have done recorded)."""
    mode = jev_mode()
    if mode == "off" or pending is None:
        return core
    bound = condition_answer(state.get("task_state"))
    if bound is not None:  # FIXES.md B: the data confirm's yes/no, bound in code this turn; no Jev read
        if bound["value"] == "yes":
            after, action = confirmed_violation_core(core, bound)
        else:
            after, action = core, f"answer_{bound['value']}"
        record_event(context, state, "core.jev_answer", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis}, "judged": {"by": "code", "value": bound["value"]},
            "contract": (bound.get("labels") or {}).get("contract", "")})
        if after is not core:
            return after if mode == "on" else core
    waiting = pending_condition(state.get("task_state")) if bound is None else None
    if waiting is not None:  # jev-confirm-2026-10-28: the code bound no yes/no, so the confirm is unsettled
        from ..interpretation.task_answers import follow_up_reply
        from ..llm import latest_user_message

        reply = follow_up_reply(latest_user_message(state.get("messages") or []))
        # Layer 1 (a Jev read of the reply) was withdrawn offline (L1 6/22, L2, L3): only layer 2 runs -- an
        # unsettled data confirm is asked again, never a DO.
        read = {"answer": "unread", "confidence": 0.0}
        after, action = confirmed_core(core, waiting, reply, read)
        record_event(context, state, "core.jev_confirm", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis}, "read": read})
        if after is not core:
            return after if mode == "on" else core
    question = asked_contract_question(state.get("task_state"))
    if question is not None:  # the answer turn: Jev reads the answer against the line the question quoted
        from ..interpretation.task_answers import follow_up_reply
        from ..llm import latest_user_message

        answer = follow_up_reply(latest_user_message(state.get("messages") or []))  # the reply, not the old goal
        try:
            judged = judge_answer(question["labels"]["contract"], question.get("user_quote", ""),
                                  question.get("question", ""), answer)
        except Exception as exc:  # noqa: BLE001 -- the call as it came, and says so
            judged = {"answer": f"not_run:{type(exc).__name__}", "confidence": 0.0}
        after, action = answered_core(core, question, answer, judged)
        record_event(context, state, "core.jev_answer", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis}, "judged": judged,
            "contract": question["labels"]["contract"]})
        if after is not core:
            return after if mode == "on" else core
    if core.kind == "DO" and core.workflows:  # PLAN-J2.md step 1'': typed data checks against the DO's workflows
        try:
            typed = check_typed_data(user_task, core.workflows)
        except Exception as exc:  # noqa: BLE001 -- the call as it came, and says so
            typed = {"violated": None, "error": type(exc).__name__}
        from ..interpretation.task_answers import follow_up_reply
        from ..llm import latest_user_message

        reply = follow_up_reply(latest_user_message(state.get("messages") or []))
        after, action = stated_violation_core(core, typed, reply, state.get("task_state"),
                                              latest_user_message(state.get("messages") or []))
        if after is core:
            after, action = conditioned_core(core, typed, asked_sentences(state.get("task_state")),
                                             condition_asked(state.get("task_state")))
        record_event(context, state, "core.jev_condition", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis}, "typed": typed})
        if after is not core:
            return after if mode == "on" else core
    if core.kind == "CLARIFY" and not linked_already(state.get("task_state")):  # LINKS.md step 4
        try:
            pick = check_result(user_task)
        except Exception as exc:  # noqa: BLE001 -- the call as it came, and says so
            pick = {"result": f"not_run:{type(exc).__name__}", "confidence": 0.0}
        after, action = linked_core(core, pick)
        record_event(context, state, "core.jev_link", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis, "workflows": after.workflows}, "pick": pick})
        return after if mode == "on" else core
    try:
        read = pending.result(timeout=TIMEOUT * 3)
    except Exception as exc:  # noqa: BLE001 -- any failure leaves the call as it came, and says so
        record_event(context, state, "core.jev_guard", "classify",
                     {"status": f"not_run:{type(exc).__name__}", "mode": mode, "kind_before": core.kind})
        return core

    policy = getattr(context, "project_policy", None)
    after, action = agreed_fact_core(core, read, user_task, decision, policy, asked_sentences(state.get("task_state")),
                                     asked_doubts(state.get("task_state")))
    if action not in ("not_acting", "no_sentence"):
        record_event(context, state, "core.jev_agent", "classify", {
            "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
            "would_have": {"kind": after.kind, "basis": after.basis}, "sentence": read.get("sentence")})
    if after is not core:
        return after if mode == "on" else core

    def clarify():
        from ..interpretation.core_decision import _clarify_need

        return _clarify_need(decision, decision.capability_check, task=user_task)

    after, action = guarded_core(core, read, clarify, asked_sentences(state.get("task_state")))
    if action == "ask" and after.workflows:  # ANSWERS.md: the contract line the unsure sentence depends on
        try:
            pick = pick_contract(user_task, after.facts[0].user_quote, after.workflows)
        except Exception as exc:  # noqa: BLE001 -- asked without a line, as before
            pick = {"contract": None, "error": type(exc).__name__}
        read = {**read, **{f"pick_{key}": value for key, value in pick.items()}}
        if pick.get("contract"):
            named = [pick["contract_workflow"], *(w for w in after.workflows if w != pick["contract_workflow"])]
            fact = after.facts[0].model_copy(update={"contract_quote": pick["contract"], "workflows": named})
            after = after.model_copy(update={"facts": [fact], "workflows": named})
    record_event(context, state, "core.jev_guard", "classify", {
        "status": "checked", "mode": mode, "action": action, "kind_before": core.kind, "basis_before": core.basis,
        "would_have": {"kind": after.kind, "basis": after.basis, "workflows": after.workflows},
        "jev": read})
    return after if mode == "on" else core
