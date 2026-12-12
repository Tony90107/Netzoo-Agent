"""The lean decider's rules as a registry (architecture repair phase 5, 2026-12-01).

Before, R0-R19 were one function whose order lived in comments ("R11 before R2/R3's questions: A173") and no rule
could be left out, so the thesis's per-rule ablation could not be run. Here each rule is a `Rule`: its id, what it
rests on (a contract field, a registry entry or a user decision), its effect, the items that first called for it and
the tests that hold it. `apply_rules` runs them in `RULES` order -- the order the one function had, unchanged -- and
skips the ids `NETZOO_LEAN_RULES_OFF` names. Each rule's text is in the module docstring of `netzoo_agent_core.lean`.

The bodies are the former function's, moved as they were: replayed on every saved form, every decision is the same
(docs/research-log/arch-fix-2026-12-01). `docs/LEAN_RULES.md` is generated from this registry (`provenance_table`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

__all__ = ["RULES", "Rule", "RuleState", "off_rules", "run_rules"]


@dataclass
class RuleState:
    """The decision as the rules shape it: the model's form, then each rule's change."""

    task: str
    raw: dict
    steps: list[str]
    kind: str
    question: str
    reply: str
    rules: list[str] = field(default_factory=list)
    decline_quote: str = ""
    partial_quote: str = ""
    """R20: the request's words for the result no workflow gives, when the rest of the request is planned."""
    partial_line: str = ""
    """R6b: the code-written not-done line for the partial part (its words and the capability sheet's reason)."""
    known: dict = field(default_factory=dict)
    """What the profile's research ledger holds for files the request names (phase 7.5): {"organism": {...}}."""


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    basis: str
    """What the rule rests on: a contract field, a registry entry, or the user's decision (dated)."""
    effect: str
    origin: str
    """The items or live sessions that first called for it."""
    tests: tuple[str, ...]
    """The test files with a test that fails when the rule is left out (measured: docs/research-log/arch-fix-2026-12-01
    rule_tests.sh); R15 and R17 run in `lean.decide` and are not listed."""
    apply: Callable[[RuleState], None]


# --- the rules, in the order they run -----------------------------------------------------------------------------

def _r0(s: RuleState) -> None:
    from . import prep_steps

    ordered = sorted(s.steps, key=lambda name: name not in prep_steps())  # sorted is stable
    if ordered != s.steps:
        s.steps = ordered
        s.rules.append("R0: preparation steps run first")


def _r12(s: RuleState) -> None:
    from .request_facts import _data_unit_swap, data_unit_label

    swapped = _data_unit_swap(s.task, s.steps)
    if swapped != s.steps:
        s.rules.append(f"R12: the request's data unit is {data_unit_label(s.task)}, so {s.steps} became {swapped}")
        s.steps = swapped


def _r4(s: RuleState) -> None:
    from . import _specs
    from .request_facts import _per_sample_version, expression_without_networks

    if s.steps and s.steps[0] == "PORCUPINE" and expression_without_networks(s.task):  # the first step
        from ..routing.data_unit import data_unit_of

        builder = "SCORPION" if data_unit_of(s.task) == "single_cells" else "LIONESS-PANDA"
        s.steps = [builder, *s.steps]
        s.rules.append(f"R4: PORCUPINE reads sample-specific networks and the request has expression, so {builder} first")
    for index, name in enumerate(s.steps):
        if name == "PORCUPINE" and index > 0:
            before = s.steps[index - 1]
            spec = (_specs().get(before) or {}).get("output_capability") or {}
            if "run_porcupine" not in (spec.get("handoff_targets") or []) and (swap := _per_sample_version(before)):
                s.steps[index - 1] = swap
                s.rules.append(f"R4: PORCUPINE reads per-sample networks, so {before} became {swap}")


def _r1(s: RuleState) -> None:
    from .request_facts import _found, latest_words, stated_doubt

    if (s.kind == "ASK" and s.steps and not _found(latest_words(s.task), s.raw.get("unsure_quote", ""))
            and not stated_doubt(s.task)):
        s.kind, s.question = "DO", ""
        s.rules.append("R1: no doubt stated by the user, so no question")


def _r11(s: RuleState) -> None:
    from .request_facts import per_cell_networks

    if s.kind == "DO" and (per_cell := per_cell_networks(s.task)):
        s.kind, s.question = "DECLINE", ""
        s.reply = (f'"{per_cell}": SCORPION builds one network per group of cells (at least min_cells of them), never '
                   "one per cell, and no other workflow in scope builds networks for single cells.")
        s.rules.append(f"R11: one network per cell ({per_cell})")


def _r13(s: RuleState) -> None:
    from .request_facts import expression_gone

    if s.kind == "DO" and (gone := expression_gone(s.task)) and any(
            name in s.steps for name in ("PANDA", "LIONESS-PANDA", "SCORPION", "NORMALIZE-EXPRESSION")):
        s.kind, s.question = "DECLINE", ""
        s.reply = (f'Every network workflow in scope reads a gene-by-sample (or gene-by-cell) expression matrix, none of '
                   f'them makes one, and the request says "{gone}".')
        s.rules.append(f"R13: the expression data are stated gone ({gone})")


def _r14(s: RuleState) -> None:
    from .request_facts import scorpion_input_broken

    if s.kind == "DO" and "SCORPION" in s.steps and (broken := scorpion_input_broken(s.task)):
        s.kind, s.question = "DECLINE", ""
        s.reply = broken[1]
        s.rules.append(f"R14: SCORPION input condition ({broken[0]})")


def _r2(s: RuleState) -> None:
    from ..workflow_conditions import conditions_for
    from .request_facts import _found, _stated, larger_sample_count, stated_doubt

    count = s.raw.get("sample_count")
    if not (s.kind == "DO" and isinstance(count, int) and _found(s.task, s.raw.get("sample_count_quote", ""))
            and _stated(s.task, count)):  # the words and the number itself are in the request
        return
    for name in s.steps:
        limits = conditions_for(name)
        if limits and limits.min_samples and count < limits.min_samples:
            if stated_doubt(s.task):  # 2026-11-22: the user doubts the count, so it is asked, not refused
                s.kind = "ASK"
                s.question = s.reply = (f"{name} needs at least {limits.min_samples} samples. How many usable "
                                        "samples do you have?")
                s.rules.append(f"R2: {name} minimum {limits.min_samples}, count {count} doubted by the user")
                return
            if other := larger_sample_count(s.task, limits.min_samples):  # 2026-11-30, repair 1.2: counter-evidence
                s.kind = "ASK"  # "five patients ... three biopsies each, 15 samples in all": which number is it?
                s.question = s.reply = (f'{name} needs at least {limits.min_samples} samples. The request says '
                                        f'"{s.raw.get("sample_count_quote", "")}" and "{other}": how many samples go '
                                        f"into {name}?")
                s.rules.append(f"R2: {name} minimum {limits.min_samples}, counts {count} and \"{other}\" both stated")
                return
            s.kind, s.question = "DECLINE", ""
            s.reply = f"{name} needs at least {limits.min_samples} samples; the request has {count}."
            s.rules.append(f"R2: {name} minimum {limits.min_samples} samples, request states {count}")
            return


def _r3(s: RuleState) -> None:
    from ..prior_request import _HUMAN_WORDS, _NON_HUMAN, prior_requested, sponge_blockers
    from .request_facts import _BUILD_WORDS, priors_on_hand

    task = s.task
    if s.kind == "DO" and "SPONGE-PRIORS" in s.steps and len(s.steps) > 1 and priors_on_hand(task):
        if not prior_requested(task) and not _BUILD_WORDS.search(task):  # 2026-11-22 (L046): has priors, asked none
            s.steps = [name for name in s.steps if name != "SPONGE-PRIORS"]
            s.rules.append("R3: SPONGE not asked for and the request has its own priors, so the step was dropped")
    if not (s.kind == "DO" and "SPONGE-PRIORS" in s.steps):
        return
    blockers = sponge_blockers(task)  # an unstated organism is asked about, priors-only too (2026-11-23)
    human, organism_question = _HUMAN_WORDS.search(task), ""
    if (non_human := _NON_HUMAN.search(task)) and human:  # 2026-11-30, repair 1.2: both named ("a human cohort;
        # a mouse pilot was done earlier"): the organism is asked, never refused on one of the words
        organism_question = (f'SPONGE builds human priors only. The request names "{human.group(0)}" and '
                             f'"{non_human.group(0)}": which organism are the samples for these priors from?')
        non_human = None
    if non_human:
        blockers.append(f"SPONGE builds human priors only (hg38, hg19 or T2T-CHM13); the request names "
                        f"{non_human.group(0)}")
    remembered = (s.known.get("organism") or {})
    if remembered.get("value") == "human" and not non_human and not human:
        # Phase 7.5: the user stated it for this very file before (same content); not asked again, and said where from.
        unstated = [b for b in blockers if "say whether they are human" in b]
        if unstated:
            blockers = [b for b in blockers if b not in unstated]
            s.rules.append(f'R3: organism human, as you stated on {remembered.get("stated_utc")} for '
                           f'{remembered.get("file")}: "{remembered.get("quote")}"')
    stops = [b for b in blockers if "say which one" not in b and "say whether they are human" not in b]
    if stops and non_human and not prior_requested(task) and not _BUILD_WORDS.search(task) \
            and not priors_on_hand(task) and len(s.steps) > 1:  # 2026-11-23 (A064): can't build, may have them
        organism = non_human.group(0)
        s.kind = "ASK"
        s.question = s.reply = (f"SPONGE builds human priors only, so it cannot make {organism} priors. Do you have "
                                f"{organism} motif and PPI prior files?")
        s.rules.append("R3: non-human data and no priors stated, so asked for the user's own priors")
        stops = []
        blockers = []
    if stops:
        s.kind, s.question, s.reply = "DECLINE", "", stops[0]
        s.rules.append("R3: SPONGE limit stated in the request")
    elif organism_question:
        s.kind, s.question, s.reply = "ASK", organism_question, organism_question
        s.rules.append("R3: both a human and a non-human organism named, so the organism is asked")
    elif blockers:
        s.kind, s.question, s.reply = "ASK", blockers[0], blockers[0]
        s.rules.append("R3: SPONGE needs an answer first")


def _r5(s: RuleState) -> None:
    from ..workflow_conditions import UNCLEAR_CHOICE, StatedSetting, conditions_for, setting_issue
    from .request_facts import _RE, _found, _stated_value

    if s.kind != "DO":
        return
    task = s.task
    for item in stated_settings(s):
        workflow = item["setting"].split(".", 1)[0]
        limits = conditions_for(workflow) if workflow in s.steps else None
        if limits is None:
            continue
        issue = setting_issue(limits, StatedSetting(name=item["setting"], quote=item["quote"],
                                                    value=item.get("value", "")))
        value = (item.get("value") or "").strip()
        if issue and issue.endswith(UNCLEAR_CHOICE) and value and _RE.search(
                rf"(?<![A-Za-z]){_RE.escape(value)}(?![A-Za-z])", task, _RE.I):
            # 2026-11-22 (D002): the request names the value itself ("Kendall's tau") and it is not an allowed
            # choice: a refusal with the contract's list, not a question about what was meant.
            s.kind, s.question = "DECLINE", ""
            s.reply = f'{issue.split(";")[0]}; the request asks for "{value}".'
            s.rules.append(f"R5: {item['setting']} value {value} named and not allowed by the contract")
            return
        if issue and issue.endswith(UNCLEAR_CHOICE):
            s.kind, s.question, s.reply = "ASK", issue + ".", issue + "."
            s.rules.append(f"R5: {item['setting']} value unclear")
            return
        if issue and (_found(task, item.get("value", "")) or _stated_value(task, item.get("value", ""))):
            s.kind, s.question, s.reply = "DECLINE", "", issue + "."
            s.rules.append(f"R5: {item['setting']} not allowed by the contract")
            return


def _r8(s: RuleState) -> None:
    from .request_facts import non_count_scale, normalization_asked

    if s.kind == "DO" and "NORMALIZE-EXPRESSION" in s.steps and (scale := non_count_scale(s.task)):
        if normalization_asked(s.task):
            s.kind, s.question = "DECLINE", ""
            s.reply = (f"NetZoo's normalizations (SNAIL, RLE, TMM, quantile, FPKM) take raw read counts only; the "
                       f"request states \"{scale}\" and no raw counts. With the raw count matrix, they can run.")
            s.rules.append(f"R8: SNAIL needs raw counts, request states {scale}")
        else:  # the model added SNAIL on its own to expression that is not counts (F085: TPM, log, batch-corrected)
            s.steps = [name for name in s.steps if name != "NORMALIZE-EXPRESSION"]
            s.rules.append(f"R8: SNAIL not asked for and needs raw counts ({scale}), so the step was dropped")


def _r19(s: RuleState) -> None:
    if not (s.kind == "DO" and "DIMENSION-REDUCTION" in s.steps):
        return
    from ..dimred_request import methods_named

    if len(named := methods_named(s.task)) > 1:
        from ..data.dimension_reduction import METHOD_LABELS as DIMRED_LABELS

        s.kind = "ASK"
        s.question = s.reply = ("One plan runs one method: which should run first -- "
                                + " or ".join(DIMRED_LABELS[method] for method in named)
                                + "? The others can follow on the same table.")
        s.rules.append(f"R19: several dimension-reduction methods named ({', '.join(named)})")


def _r9(s: RuleState) -> None:
    from .request_facts import single_source_comparison, stated_doubt

    if s.kind == "DO" and "SCORPION" in s.steps and (single := single_source_comparison(s.task)) \
            and stated_doubt(s.task):
        s.kind = "ASK"  # under the user's own doubt (L111 "might be a single donor, but I'm not sure"): asked
        s.question = s.reply = ("A SCORPION comparison needs at least two built networks on each side. How many "
                                "donors (or other replicates) does each side have?")
        s.rules.append(f"R9: one network per side ({single}) doubted by the user")
    if s.kind == "DO" and "SCORPION" in s.steps and (single := single_source_comparison(s.task)):
        s.kind, s.question = "DECLINE", ""
        s.reply = (f"A SCORPION comparison needs at least two built networks on each side; with \"{single}\" and no "
                   "replicate column, each side gives one network. A replicate column such as the donor, with two or "
                   "more per side, makes the comparison possible.")
        s.rules.append(f"R9: SCORPION comparison with one network per side ({single})")


def _r10(s: RuleState) -> None:
    from . import prep_steps
    from .request_facts import REFUSAL_NOTE, held_incompatible_input

    if s.kind == "DO" and s.steps and s.steps[0] not in prep_steps():  # the first step reads the user's input
        label, quote = held_incompatible_input(s.task, s.steps[0])
        if label:
            s.kind, s.question = "DECLINE", ""
            s.reply = f'{s.steps[0]} does not take {label} as input, and the request has "{quote}".'
            if note := REFUSAL_NOTE.get(label):
                s.reply += " " + note
            s.rules.append(f"R10: {s.steps[0]} input {label} is incompatible ({quote})")


def _r1b(s: RuleState) -> None:
    from .request_facts import doubt_before_run

    if (s.kind in ("DO", "EXPLAIN") and s.steps or s.kind == "DECLINE" and not s.rules
            and s.raw.get("decision") == "DECLINE") and (doubt := doubt_before_run(s.task)):
        # a model refusal too (A120); after the contract rules, whose own question (R9's donors) is more specific
        s.kind, s.question = "ASK", f'You wrote that you are not sure: "{doubt}". Which is it? Nothing runs until then.'
        s.reply = s.question
        s.rules.append("R1: the user's own doubt about this run, so a question first")


def _ungiven_results(s: RuleState) -> list[dict]:
    """R6's evidence: the blind reading's results, found in the request, that no workflow in scope gives directly."""
    from . import (_NAMED_IN_SCOPE, _group_difference_without_groups, _menu, _names_outside_method, _own_phrase,
                   _same_kind_given, scope)
    from .request_facts import _found

    givers = {key: given for key, _, given in _menu(scope())}
    found = []
    for item in s.raw.get("wanted") or []:
        quote, key = item.get("quote", ""), item.get("kind")
        if item.get("role") != "result" or not _found(s.task, quote) or key not in givers or givers[key]:
            continue  # "none" (and a key from another version of the list) is no evidence either way
        if scope() == "six" and _NAMED_IN_SCOPE.search(quote):
            continue  # "run PANDA", "SPONGE run please": the reader cannot know what a name gives; the named step does
        if _own_phrase(quote, s.steps) or _group_difference_without_groups(key, quote, s.steps):
            continue  # PORCUPINE's "pathways that vary across patients" read as a group difference (L024)
        if _same_kind_given(key, s.steps) and not _names_outside_method(s.task):
            continue  # OTTER's "fitted so that it agrees with the PPI" read for PANDA's network (B013): same typed result
        found.append(item)
    return found


def _given_results(s: RuleState, steps: list[str] | None = None) -> list[tuple[dict, frozenset[str]]]:
    """The blind reading's results, found in the request, that a step of the plan gives directly (with no plan: any
    workflow in scope), each with the workflows that give it."""
    from . import _menu, scope
    from .request_facts import _found

    givers = {key: given for key, _, given in _menu(scope())}
    plan = set(s.steps if steps is None else steps)
    return [(item, givers[item.get("kind")]) for item in s.raw.get("wanted") or []
            if item.get("role") == "result" and _found(s.task, item.get("quote", ""))
            and givers.get(item.get("kind")) and (not plan or givers[item.get("kind")] & plan)]


def _same_part(one: str, other: str) -> bool:
    """Two quotes of the same part of the request: one holds the other, or most of its words in order."""
    from . import _covered

    a, b = (one or "").strip().casefold(), (other or "").strip().casefold()
    return bool(a and b) and (a in b or b in a or _covered(one, other) or _covered(other, one))


def _r20(s: RuleState) -> None:
    """DO + partial (user decision 2026-10-23; 2026-12-06 case C3): a request asking for a result no workflow in scope
    gives and for one a step of the plan gives is planned for the second, with the first named as not done. Never a
    run of the subset on its own: the plan is shown and waits for the user, like every DO.

    The model's own refusal becomes the partial plan only when it refused that very part (its decline_quote is the
    ungiven result's words) and its form keeps the steps; a refusal for any other reason stands. Runs before the
    contract rules, so they still check the plan (a stated sample count below a minimum still refuses)."""
    from ..interpretation.reason_layers import UNMATCHED_RESULT

    if s.raw.get("wanted") is None or s.kind not in ("DO", "DECLINE") or s.rules or (s.kind == "DO" and not s.steps):
        return
    given = _given_results(s)
    steps = list(s.steps)
    if not steps:  # the model's refusal kept no steps: the one workflow that gives each other result asked for
        if not given or any(len(givers) != 1 for _, givers in given):
            return
        steps = list(dict.fromkeys(next(iter(givers)) for _, givers in given))
    ungiven = _ungiven_results(RuleState(task=s.task, raw=s.raw, steps=steps, kind=s.kind, question="", reply=""))
    if not ungiven or not given:
        return
    quote = ungiven[0].get("quote", "")
    if s.kind == "DECLINE" and not (s.raw.get("decision") == "DECLINE"
                                    and _same_part(s.raw.get("decline_quote", ""), quote)):
        return
    if s.kind == "DECLINE":
        s.reply = f"I can plan {', '.join(steps)} for the rest of the request."
    s.kind, s.question, s.partial_quote, s.steps = "DO", "", quote, steps
    s.reply = f'{s.reply}\n\nNot done: "{quote}" -- {UNMATCHED_RESULT}'.strip()
    s.rules.append(f"R20: partial: {ungiven[0].get('kind')} is given by no workflow in scope; "
                   f"{given[0][0].get('kind')} is, so the rest is planned")


def _r6b(s: RuleState) -> None:
    """A result asked for between two named sides that a planned step's group near miss covers (`group_near_miss`,
    2026-12-09: PORCUPINE finds variation across all samples, never a group comparison) is not planned: with another
    result the plan gives, a partial DO naming it as not done; alone, a refusal. The line quotes the request and states
    the capability sheet's reason (why_not, with its source): code found the two sides, so the reason is not a guess.
    Runs before R20, and applies when the request names the step too (a name does not change what PORCUPINE gives).
    The model's own refusal (live MCP 4baf58f4) gets the same line when the request names the step and the refused
    words name two sides; with no step named nothing ties the refusal to PORCUPINE, so it keeps naming the words only."""
    from . import _NAMED_IN_SCOPE, SYSTEM_NAME, _menu, group_near_miss, scope
    from .request_facts import _found

    refused = s.raw.get("decline_quote", "")
    if s.kind == "DECLINE" and not s.rules and s.raw.get("decision") == "DECLINE" and _found(s.task, refused):
        named = list(dict.fromkeys(SYSTEM_NAME.get(m.group(0).upper(), m.group(0).upper())
                                   for m in _NAMED_IN_SCOPE.finditer(s.task)))
        if near := group_near_miss("", refused, named, named=True):
            s.decline_quote, s.reply = refused, f'"{refused}" -- {near.why_not}'
            s.rules.append(f"R6b: the model's refusal names two sides for {near.workflow}'s group near miss ({refused})")
        return
    if not (s.kind == "DO" and s.steps and s.raw.get("wanted") is not None):
        return
    givers = {key: given for key, _, given in _menu(scope())}
    results = [item for item in s.raw["wanted"] if item.get("role") == "result" and _found(s.task, item.get("quote", ""))]
    hits = [(item, near) for item in results if (near := group_near_miss(item.get("kind"), item.get("quote", ""),
                                                                         s.steps))]
    if not hits:
        return
    (item, near), quote = hits[0], hits[0][0].get("quote", "")
    line = f'"{quote}" -- {near.why_not}'
    rest = [other for other in results if all(other is not hit for hit, _ in hits)
            and (givers.get(other.get("kind")) or frozenset()) & set(s.steps)]
    if rest:
        s.partial_quote, s.partial_line = quote, line
        s.reply = f"{s.reply}\n\nNot done: {line}".strip()
        s.rules.append(f"R6b: partial: two sides named for {near.workflow}'s group near miss ({quote}); "
                       "the rest is planned")
    else:
        s.kind, s.question, s.decline_quote, s.reply = "DECLINE", "", quote, line
        s.rules.append(f"R6b: two sides named for {near.workflow}'s group near miss ({quote})")


def _r6(s: RuleState) -> None:
    from . import scope
    from ..interpretation.reason_layers import UNMATCHED_RESULT

    if not (s.kind == "DO" and s.raw.get("wanted") is not None) or s.partial_quote:
        return  # R20 already named the part no workflow gives
    for item in _ungiven_results(s):
        quote = item.get("quote", "")
        s.kind, s.question, s.decline_quote = "DECLINE", "", quote
        s.reply = f'"{quote}" -- {UNMATCHED_RESULT}'
        s.rules.append(f"R6: {item.get('kind')} is given by no workflow in scope ({scope()})")
        return


def stated_settings(s: RuleState) -> list[dict]:
    """The settings the form read whose words are in the request (R5 checks them; the plan notes show them)."""
    from .request_facts import _found
    from .stated_settings import misfiled_boolean

    return [item for item in s.raw.get("settings") or []
            if _found(s.task, item.get("quote", "")) and not misfiled_boolean(item)]


RULES: tuple[Rule, ...] = (
    Rule("R6b", "a comparison between two named sides that the step's group near miss covers",
         "capability sheet near miss (porcupine.no_differential_expression, Belova et al. 2023); PORCUPINE expert "
         "via the user 2026-12-09",
         "DO becomes DECLINE, or a partial DO, with the sheet's reason", "live MCP a05db5e8 (2026-12-09)",
         ("tests/test_lean_decider.py",), _r6b),
    Rule("R20", "DO + partial: plan what a step gives, name what none gives",
         "user decision 2026-10-23 (DO + partial); capability sheet; blind reading",
         "DO, or the model's refusal of that part, becomes a partial DO", "2026-12-06 C3",
         ("tests/test_lean_decider.py",), _r20),
    Rule("R0", "preparation steps run first",
         "registry: lines marked \"a preparation step\"",
         "reorders the steps", "2026-11-20 lean design",
         ("tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r0),
    Rule("R12", "the request's data unit picks the network builder",
         "KNOWN_LIMITATIONS (only single cells go to SCORPION); routing.data_unit",
         "swaps SCORPION and the bulk builders", "2026-11-22",
         ("tests/test_lean_decider.py",), _r12),
    Rule("R4", "PORCUPINE reads per-sample networks",
         "porcupine.yaml inputs; output_capability.handoff_targets",
         "adds or swaps the network builder before PORCUPINE", "2026-11-20 lean design",
         ("tests/test_lean_decider.py",), _r4),
    Rule("R1", "a question needs the user's own doubt",
         "user decision 2026-11-21",
         "ASK becomes DO when the request states no doubt", "F036",
         ("tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r1),
    Rule("R11", "no network per individual cell",
         "scorpion.yaml (one network per group of cells)",
         "DO becomes DECLINE", "L163; runs before R2/R3's questions (A173)",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py"), _r11),
    Rule("R13", "expression data stated gone",
         "every in-scope workflow needs an expression matrix; none makes one",
         "DO becomes DECLINE", "A114 (2026-11-23)",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py"), _r13),
    Rule("R14", "SCORPION's input conditions",
         "scorpion.yaml (groups of at least 30 cells); scorpion_io (non-negative values)",
         "DO becomes DECLINE", "2026-11-23",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py"), _r14),
    Rule("R2", "sample minimums",
         "workflow_conditions.min_samples",
         "DO becomes DECLINE, or ASK when doubted or contradicted", "2026-11-21; repair 1.2 counter-evidence",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py"), _r2),
    Rule("R3", "SPONGE's limits",
         "prior_request.sponge_blockers; execution_sponge non-human check",
         "drops SPONGE, or DO becomes ASK or DECLINE", "L046, A064; user 2026-11-23 (organism asked)",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py", "tests/test_lean_graph.py",
          "tests/test_six_package_chain_2026_11_28.py"), _r3),
    Rule("R5", "settings the contract does not allow",
         "workflow_conditions.setting_issue",
         "DO becomes ASK or DECLINE", "D002",
         ("tests/test_lean_decider.py",), _r5),
    Rule("R8", "normalizations take raw counts",
         "advisor 2026-11-11; normalize_expression contract",
         "DO becomes DECLINE, or the step is dropped", "F085; repair 1.1 negation",
         ("tests/test_lean_counter_evidence.py", "tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r8),
    Rule("R19", "one dimension-reduction method per plan",
         "reduce_dimensions contract",
         "DO becomes ASK", "2026-11-30",
         ("tests/test_dimension_reduction.py",), _r19),
    Rule("R9", "a SCORPION comparison needs two networks per side",
         "scorpion.yaml (comparisons)",
         "DO becomes DECLINE, or ASK when doubted", "L111",
         ("tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r9),
    Rule("R10", "an input the first step's contract refuses",
         "output_capability.incompatible_input_artifacts; workflows/*.yaml refuses_input",
         "DO becomes DECLINE", "F080; repair 1.2",
         ("tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r10),
    Rule("R1b", "the user's own doubt about this run",
         "user decision 2026-11-22",
         "DO, EXPLAIN or a model refusal becomes ASK", "A120",
         ("tests/test_lean_decider.py",), _r1b),
    Rule("R6", "a result no workflow in scope gives",
         "capability sheet (produces, near misses); blind reading",
         "DO becomes DECLINE", "user 2026-11-20; L024, B013",
         ("tests/test_lean_decider.py", "tests/test_lean_graph.py"), _r6),
)
"""In the order they run. Changing the order changes decisions: replay first."""


def off_rules() -> frozenset[str]:
    """The rule ids NETZOO_LEAN_RULES_OFF names (comma-separated), for ablation; none by default."""
    from ..switches import value

    return frozenset(item for item in value("NETZOO_LEAN_RULES_OFF").split(",") if item)


def run_rules(state: RuleState, off: frozenset[str] | None = None) -> RuleState:
    off = off_rules() if off is None else off
    for rule in RULES:
        if rule.id not in off:
            rule.apply(state)
    return state


def provenance_table() -> str:
    """docs/LEAN_RULES.md's table: each rule, what it rests on, its effect, where it came from and its tests."""
    rows = ["| Rule | What | Rests on | Effect | First called for by | Tests that fail without it |",
            "|---|---|---|---|---|---|"]
    for rule in RULES:
        rows.append(f"| {rule.id} | {rule.title} | {rule.basis} | {rule.effect} | {rule.origin} | "
                    + (", ".join(f"`{path}`" for path in rule.tests) or "none") + " |")
    return "\n".join(rows)

