"""The capability check: what the request asks for, and which sheet entry gives it (Log 387).

Log 385: routing quoted the wanted result correctly 42 times in 45, then had
to name it with the nearest artifact of a vocabulary that has no "none of
these", so pseudotime, splicing and spatial deconvolution became TF networks.
Here the model reads the request sentence by sentence, quotes each thing it
asks for, and lists the capability-sheet entries that give it -- an empty list
is a normal answer. Entry ids are enums of the sheet, so none can be invented;
quotes and sentence coverage are checked in code
(`interpretation.capability_check`).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from ..capability_sheet import not_produced_ids, produces_ids
from .request_facts import FactConflict, RequestFact

__all__ = ["APPROVING_RUN_VERDICTS", "CapabilityCheck", "CheckedRequirement",
           "RequirementKind", "RunVerdict", "RunVerdictName", "full_gap", "schema_version",]

RequirementKind = Literal["result", "about_methods", "context"]


"""Sentences after the twelfth are not read; the coverage check lists them as not checked."""


@lru_cache(maxsize=4)
def _method_fields(compact: bool = False, described: bool = True, single_cell: bool = True) -> dict[str, Any]:
    """M1 (2026-10-14): the method, settings and data size an ask states, as typed values with their words.

    Final acceptance a24b: OTTER "with an L1 sparsity penalty of 0.1", GIRAFFE with "its regularisation lambda",
    "the TIGER Bayesian model", "one OTTER network per sample, LIONESS-style", "exactly two RNA-seq samples" and
    "20,000 genes and 800 proteins for our 300 patients" were all read, but only as context or as a requirement
    beside the ask, so the result was credited to the workflow that cannot run it that way. Names are enums of
    the registry (`workflow_conditions`); code keeps a value only when its words are in the request and judges it.
    The defaults read recordings from before M1, which state none of these.

    `described` False (ROUND-05, reading shape 3): a setting's name points to the description given once for the
    request's settings instead of repeating it. The provider's schema inlines every reference, so the ~3.8k-character
    list of what each setting does was sent once per sentence, once per open-choice option and once for the request
    (3 copies for a one-sentence request, 14 for twelve).
    """
    from ..method_names import UNREGISTERED, method_names, setting_meanings, setting_names

    # Compact (M2, live m2b P30): the backup model's provider takes at most 1,000 enum values per schema, counted
    # for every sentence; names are then strings, and code reads any name not registered as unregistered.
    method = str if compact else Literal[(*method_names(), UNREGISTERED, "none")]  # type: ignore[valid-type]
    setting = create_model(
        "StatedSetting", __config__=ConfigDict(extra="forbid"),
        name=(str if compact else Literal[(*setting_names(single_cell), UNREGISTERED)], Field(description=(  # type: ignore
            "The registered setting the words set, as WORKFLOW.setting; unregistered when none of these is it. "
            + ("What each registered setting does (the registry's own description): " + " | ".join(setting_meanings(single_cell))
               if described else "What each registered setting does is described under conditions.settings.")))),
        quote=(str, Field(description="Exact words of the request naming the setting.")),
        value_quote=(str, Field(description="Exact words of the request giving its value; empty when none is given.")))
    count = create_model(
        "StatedCount", __config__=ConfigDict(extra="forbid"),
        count=(int, Field(description="The number the words state.")),
        quote=(str, Field(description="Exact words of the request stating it.")))
    addition = create_model(
        "Addition", __config__=ConfigDict(extra="forbid"),
        quote=(str, Field(description="Exact words of the request that add it.")),
        adds=(Literal["omics_layer", "regulator_class", "group_overlap", "other"], Field(description=(
            "What it adds: a further omics layer, a further class of regulators, letting items belong to several "
            "groups, or anything else."))))
    return {
        # M2 (a24b MX03, MX09): "a DRAGON network between the proteome and the transcriptome ..., and please fold the
        # metabolome ... into the same model as a third layer" was one ask of three layers, so the two-layer network
        # was refused with the third; the additions are typed with their words, and code reads the result without them.
        "adds": (list[addition], Field(default_factory=list, description=(
            "Words in this ask that add something to a result the same ask also names on its own -- one item per "
            "addition; empty when the ask names one result as a whole."))),
        "named_method": (method, Field(default="none", description=(
            "The method the request names for this result: a registered workflow, or LIONESS for any LIONESS "
            "version; unregistered when it names a method, model or variant not in this list (including a LIONESS "
            "version of a workflow that has none here); none when it names no method."
            + (f" Registered: {', '.join(method_names())}." if compact else "")))),
        "named_method_quote": (str, Field(default="", description=(
            "Exact words of the request naming the method; empty when none is named."))),
        "settings": (list[setting], Field(default_factory=list, description=(
            "Each setting of the method the request gives for this result -- a parameter, penalty, threshold, "
            "precision, output format or hardware -- one item per setting; empty when it gives none. Not the input "
            "data."))),
        "sample_count": (int | None, Field(default=None, description=(
            "How many samples, patients or profiles the request says the data for this result has; null when it "
            "does not say."))),
        "sample_count_quote": (str, Field(default="", description=(
            "Exact words of the request stating that number; empty when it is null."))),
        "feature_counts": (list[count], Field(default_factory=list, description=(
            "Each number of genes, proteins or other features the request says the data for this result has, one "
            "item per data type; empty when none is stated."))),
    }


def schema_version() -> int:
    """ROUND-04 (collab/ROUND-04-PLAN.md): the reading shape the check asks for. 1: counts and settings on every ask
    and again for the request. 2: once, for the request, each with the asked results it applies to. Set by
    NETZOO_CHECK_SCHEMA; 1 until the user accepts another. 3 (ROUND-05): shape 1, but an ask's settings point to the
    request's description of each setting rather than repeating it (ROUND-04: shape 2 was not adopted)."""
    from ..switches import value

    return int(value("NETZOO_CHECK_SCHEMA"))


_ASK_METHOD_FIELDS_V2 = ("adds", "named_method", "named_method_quote")
"""ROUND-04: what an ask still says of its method in shape 2 -- the counts and settings are the request's."""


@lru_cache(maxsize=8)
def _ask_model(compact: bool = False, version: int = 1, single_cell: bool = False) -> type[BaseModel]:
    """One asked-for result and the sheet entries that give it (shared by the check and its re-read).

    `compact`: entry ids and names as strings, for the backup model's provider (see `_method_fields`); code drops
    ids not on the sheet."""
    produces = str if compact else Literal[produces_ids(single_cell)]  # type: ignore[valid-type]
    not_produced = str if compact else Literal[not_produced_ids(single_cell)]  # type: ignore[valid-type]
    return create_model(
        "Ask",
        __config__=ConfigDict(extra="forbid"),
        mutation_origin=(Literal["somatic", "germline", "not_stated"], Field(default="not_stated",
            description="Origin of the mutation data for THIS result; somatic, germline, or not stated.")),
        value_type=(Literal["continuous", "binary", "not_stated"], Field(default="not_stated",
            description="Measurements for THIS result: continuous, binary, or not stated.")),
        mirna_driver=(Literal["target_prior", "measured_expression", "not_stated"], Field(default="not_stated",
            description="Required source driving miRNA links for THIS result; not merely data the user has.")),
        quote=(str, Field(description="Exact contiguous words from the sentence, copied without translation.")),
        delivered_by=(list[produces], Field(description=(
            "The PRODUCES entries whose result gives what the quote asks for, as asked; empty when none does."))),
        not_by=(list[not_produced], Field(description=(
            "NOT PRODUCED entries that describe what the quote asks for; may be empty."))),
        # Log 388: code checks these against each entry's granularity and layers (Log 387 G5:
        # a per-patient network credited to OTTER, a three-layer network to DRAGON).
        # per-group-scale-2026-10-29 (j6 X30): "one network per stage, each built from all 12 samples of that stage"
        # had no value but per_sample, which ruled out OTTER.
        scale=(Literal["per_sample", "per_group", "whole_cohort", "unstated"], Field(description=(
            "per_sample: one result for each sample, patient or individual. per_group: one result for each group, "
            "condition, stage or time point, built from all that group's samples together. whole_cohort: one "
            "result for all the samples together. unstated: the request does not say."))),
        omics_layers=(int, Field(description=(
            "How many different omics data types the asked-for result must model together; 0 when it is not a "
            "multi-omic result."))),
        # Log 389: typed attributes code compares with each entry (Log 388: per-cell networks
        # credited to LIONESS, lncRNA regulators to PUMA, the sign of regulation to PANDA).
        data_unit=(Literal["bulk_samples", "single_cells", "not_stated"], Field(description=(
            "What each unit of the asked-for result is computed from: bulk samples (tissues, patients, cell "
            "lines), or single cells."))),
        regulator_kinds=(list[Literal["tf", "mirna", "lncrna", "other"]], Field(description=(
            "The kinds of regulators the asked-for result must contain; empty when it is not about regulators."))),
        needs_sign=(bool, Field(description=(
            "Whether the asked-for result must say if a regulator activates or represses its targets."))),
        # Log 394 (Log 390 LN8: communities of a gene-gene co-expression network went to CONDOR).
        # 2026-10-22 (user decision): "none" was also the only answer when the request said nothing about a network,
        # and code reads it as "the user has none" (R22-A); not_stated keeps the two apart.
        input_network=(Literal["regulator_gene", "gene_gene", "other", "none", "not_stated"], Field(description=(
            "The kind of existing network the asked-for result is computed from: regulator_gene (regulators "
            "linked to target genes), gene_gene (e.g. co-expression), other (e.g. protein interactions); none when "
            "the request says the user has no such network or the result is not computed from one; not_stated "
            "when the request does not say."))),
        # Log 402, re-applied in Log 403: result forms no registered workflow gives (heldout7 ON5,
        # heldout8 QN5/QN8/QN10, heldout10 SN1/SN5).
        # 2026-10-22 (user decision; h5 Q26 "split the tumors into 2-5 subtypes" typed several_groups and refused):
        # a grouping result whose request says nothing about overlap had no value but a guess.
        group_membership=(Literal["one_group", "several_groups", "not_stated", "not_about_groups"], Field(description=(
            "When the asked-for result groups genes, regulators or samples: one_group when the request says each "
            "belongs to only one group, several_groups when it says each may belong to several groups at once, "
            "not_stated when it does not say; not_about_groups when the result does not group them."))),
        time_model=(Literal["dynamic", "not_dynamic"], Field(description=(
            "dynamic: the asked-for result must model how the system changes from one time point to the next "
            "(time lags, transitions, trajectories). not_dynamic otherwise, including results compared between or "
            "related to time points, stages or follow-up."))),
        spatial=(Literal["uses_neighbors", "not_spatial"], Field(description=(
            "uses_neighbors: the asked-for result must use where samples sit in space or which are neighbours."))),
        # Log 403 (plan item 2): asking whether a method gives a result is still asking for that result;
        # how it was asked is kept apart from what is asked for.
        asked_as=(Literal["request", "question"], Field(description=(
            "request: the user wants the result produced. question: the user asks whether, or which, method "
            "produces it."))),
        **{name: field for name, field in _method_fields(compact, described=version != 3, single_cell=single_cell).items()
           if version != 2 or name in _ASK_METHOD_FIELDS_V2},
    )


"""Log 412: the conditions a request states outside the sentence of an ask, as typed values.

heldout17 KN1 ("The 80 samples are cells from a single 10x run.") and KN3 ("The two layers were not
measured on the same samples."): the check filed each condition as something the user has, and judged
the ask from its own sentence (data_unit not_stated), so a per-sample co-expression network and a
DRAGON network were credited 4 times in 4. Each condition comes with the words that state it; code
keeps one only when those words are in the request, and applies it to the asks
(`interpretation.capability_check`).
"""


"""Core decision phase 2: `other` keeps any other uncertainty with its words -- the second reader that rule R1 asks
the fact agent's words to agree with (the fixed dimensions above still drive only the legacy asks)."""


"""Items 4-5 live check c2 (2026-10-14): "Name the output after our project, ZEBRA." was filed as what a result must
contain, answered `violates` for DRAGON, and the supported network was refused. `not_about_results` -- the requirement
sets the result files' names, format or folder, or how the user runs the analysis -- removes nothing, as `unrelated`."""


class CheckedRequirement(BaseModel):
    """One verified requirement and what the sheet says about it."""

    model_config = ConfigDict(extra="forbid")
    quote: str
    kind: RequirementKind
    status: Literal["available", "with_step", "partial", "not_available", "not_checked", "needs_fact"]
    """`not_checked` for about_methods and context; `not_available` when no produces entry gives it;
    `partial` when one reading of the passage names an entry and another names none."""
    delivered_by: list[str] = Field(default_factory=list)
    not_by: list[str] = Field(default_factory=list)
    attrs: dict[str, Any] = Field(default_factory=dict)
    """The ask's typed attributes (scale, layers, data unit, regulators, sign), for the second opinion."""
    blank: bool = False
    """Log 397: no reading named any sheet entry, delivering or not -- a verdict with no reason."""
    second_opinion: bool = False
    """Log 390: credited by the second opinion on a conflict with an exact routing match."""
    asked_as: Literal["request", "question"] = "request"
    """Log 403: whether the user wants it produced or asks whether/which method produces it."""
    violations: list[str] = Field(default_factory=list)
    """Log 414: why a credited workflow was removed -- it cannot meet a requirement the request states
    elsewhere (code-rendered from the condition check's answer)."""
    depends_on: str | None = None
    """Verdict layer step 2 (status needs_fact): the dimension the user said they do not know, on which the result's
    workflows differ."""
    outcomes: dict[str, list[str]] = Field(default_factory=dict)
    """Verdict layer step 2: for each value of `depends_on`, the produces entries that give the result."""
    unknown_quote: str = ""
    """Verdict layer step 2: the user's words saying they do not know it."""
    file_checked: str | None = None
    """Item 5 (2026-10-14): a dimension the user said they do not know that the workflow's own input check settles from
    the files before it runs (`needed_facts.FILE_CHECKED`); it is said with the result, never asked."""
    method: dict[str, Any] = Field(default_factory=dict)
    """M1 (2026-10-14): the ask's named method, settings and data size whose words are in the request
    (`interpretation.capability_check.verified_method`); every later step that credits a workflow holds it to them."""
    limits: list[str] = Field(default_factory=list)
    """M1: why a credited workflow cannot run as asked -- not the named method, a setting it lacks or a value it does
    not take, too few samples, too much data (code-rendered from `workflow_conditions`)."""
    instead: list[str] = Field(default_factory=list)
    """M1: produces entries of workflows that give the result by a method the request did not name; said as
    alternatives, never as the result asked for."""
    defaults: list[str] = Field(default_factory=list)
    """M1: produces entries of workflows that give the result with their own settings, only not with the stated ones;
    the workflow is offered as that (a run of it is held for the user), so the result is not a full gap."""
    by_code: bool = False
    """Phase 5b (spec 13.3): the wait is on a count the user gave as candidates, and code judged each candidate
    (`interpretation.count_alternatives`); a code-verified fact, never a legacy dimension's shadow."""
    outcome_notes: dict[str, str] = Field(default_factory=dict)
    """Phase 5b: for a candidate count whose workflows lose a credit, the contract limit that removes it."""
    fact_ids: list[str] = Field(default_factory=list)
    """ROUND-03: the facts of `CapabilityCheck.facts` its method was compiled from and judged on (a derived total
    with its parts), and the candidate count it waits on; empty in recordings from before ROUND-03."""
    blocks: list[str] = Field(default_factory=list)
    """ROUND-17: the workflows this not-available row shows cannot run as asked (a setting set apart, a stated
    requirement they violate); every other row resting on them alone is held with it (`same_run.same_run_holds`)."""
    doubted_forms: list[str] = Field(default_factory=list)
    """jev-overlap ROUND-2: typed result forms Jev's read of the request's words did not confirm (`group_membership`);
    their form reason is never said (`stated_reasons._form_reasons`). Nothing else about the row changes."""


def full_gap(results: list[CheckedRequirement], unchecked: list[str]) -> bool:
    """Every result is not available, every sentence was read, and no workflow could give a result with its own
    settings in place of the stated ones (M1: that workflow is offered, and a run of it is held for the user)."""
    return bool(results) and not unchecked and all(item.status == "not_available" and not item.defaults
                                                   for item in results)


class CapabilityCheck(BaseModel):
    """The turn's capability check, as the reply and the card read it."""

    model_config = ConfigDict(extra="forbid")
    requirements: list[CheckedRequirement] = Field(default_factory=list)
    unchecked: list[str] = Field(default_factory=list)
    """Request sentences no verified requirement covers (the coverage check)."""
    full_gap: bool = False
    """Every result is not available and every sentence was read: no workflow is the answer."""
    unavailable: bool = False
    """Log 394: the check could not run this turn (its budget spent, or the model failed twice)."""
    provisional: bool = False
    """Log 401: only the backup model read the request (the check's own model failed), so what it
    found is reported but never acted on -- a gap it finds does not clear routing (Log 400: all three
    false gaps of heldout9 came from the backup model)."""
    cleared: list[str] = Field(default_factory=list)
    """Log 392: the routing candidates a full gap cleared, so an outside-step note tied to one
    of them (ALPACA beside CONDOR) is still said."""
    conditions: dict[str, str] = Field(default_factory=dict)
    unknown_domains: dict[str, dict[str, Any]] = Field(default_factory=dict)
    unknown_scopes: dict[str, list[str]] = Field(default_factory=dict)
    """Verified unknown-fact quote -> exact result quotes it affects; absent means shared (legacy compatible)."""
    """Log 412: the request-level conditions whose words were found in the request and that rule results out
    (e.g. data_unit single_cells), applied to every ask they concern."""
    unknowns: list[list[str]] = Field(default_factory=list)
    """Verdict layer step 2: (dimension, the user's words) for each fact the user said they do not know."""
    gap_unconfirmed: bool = False
    """Log 403: a full gap the second opinion was owed but could not give (its budget spent, or the
    model failed), so, as for the backup model, the gap is reported unconfirmed and clears nothing
    (traces: 11 second opinions blocked by the turn budget on h8-h9, o10, f10)."""
    goal: str = ""
    """Core decision spec, phase 1: result_named, method_named or purpose_only, kept only when its words are in the
    request (`interpretation.capability_check.verified_goal`); empty when unread or unverified."""
    goal_quote: str = ""
    ruled_out: dict[str, str] = Field(default_factory=dict)
    """Phase 4b: each input kind the user says they do not have, with their verified words."""
    only_inputs: list[str] = Field(default_factory=list)
    only_inputs_quote: str = ""
    """Phase 4b: the input kinds the user says are all they have, with their verified words (the rest are absent)."""
    linked: dict[str, list[str]] = Field(default_factory=dict)
    """couldn't-match-2026-11-18: the reading's own sheet links per asked sentence, before the check judged them. Only
    the nearest-workflow line of a full gap reads it (`interpretation.nearest_workflows`); it credits nothing."""
    open_goal_quote: str = ""
    """ROUND-21 (R21-A): on a full gap no reason can be given for, the request's verified words asking for an analysis
    that names no result (`interpretation.goal_read`); the turn is CLARIFY, not DECLINE."""
    claim_sentences: dict[str, list[str]] = Field(default_factory=dict)
    """ROUND-20: for each registry-wide claim (causal, prediction, delivery), the request sentences holding its verified
    words; a registry-wide reason is said only for a result in one of them (`stated_reasons.stated`)."""
    count_alternatives: list[dict[str, Any]] = Field(default_factory=list)
    """Phase 5b: each count the user gave as candidates ({of, quote, values}), its words and numbers verified."""
    uncertain_quotes: list[str] = Field(default_factory=list)
    """Phase 2 R1: the request's words the check read as the user not knowing or not having decided something (any
    unknown fact, any open choice); the fact agent's words must agree with one of them."""
    stated_quotes: list[str] = Field(default_factory=list)
    """Phase 2 R4: the request's words for each condition, method and setting the reading typed with a definite
    value; a fact proposed from inside them is stated, not uncertain."""
    facts: list[RequestFact] = Field(default_factory=list)
    """ROUND-03: the request's counts and settings, each kept once with every read of it
    (`interpretation.request_facts`); the results cite them by id."""
    fact_conflicts: list[FactConflict] = Field(default_factory=list)
    """ROUND-03: where a result's own value and a request-level one disagreed, which was used and why."""

    def results(self) -> list[CheckedRequirement]:
        return [item for item in self.requirements if item.kind == "result"]

    def needed_facts(self) -> list[CheckedRequirement]:
        """Verdict layer step 2: results that wait on a fact the user said they do not know."""
        return [item for item in self.results() if item.status == "needs_fact"]

    def unconfirmed(self) -> bool:
        """Log 403: nothing this turn's check says was confirmed by the check's own model."""
        return self.unavailable or self.provisional or self.gap_unconfirmed


RunVerdictName = Literal["agrees", "no_result", "not_on_sheet", "no_check_model", "user_selected", "contract_rules",
                         "other_workflow", "partial_gap", "outside_step", "needs_fact", "unread", "gap", "unconfirmed"]

APPROVING_RUN_VERDICTS = frozenset({"agrees", "no_result", "not_on_sheet", "no_check_model", "user_selected",
                                    "contract_rules"})  # contract_rules: the lean decider's rules (2026-11-20)
"""agrees: the run's workflow gives every result asked for, directly; no_result: the check found nothing asked for
beyond running it; not_on_sheet: not an analysis workflow (STRING download, own rules); no_check_model: nothing is
configured to read the check (tests, the routing harness -- never production); user_selected: the user picked the
workflow from what an earlier turn offered, or continues a plan made under an approving verdict."""


class RunVerdict(BaseModel):
    """Verdict layer items 1-2 (2026-10-14): the capability verdict a run is planned under.

    Until now only a full gap changed a run (3578b00); `other_workflow` and `partial_gap` were recorded beside a
    run that went ahead. Routing, the reply, the Plan Evaluator and the executor gate read this one record, so a
    run the check did not approve is never an approved plan.
    """

    model_config = ConfigDict(extra="forbid")
    action: str
    verdict: RunVerdictName
    request_sha256: str = ""
    """The full request message the verdict was given for (stamped by `classify_task`); a plan for another fails."""
    held: bool = False
    """The run was not planned: the reply says why and offers it for the user to confirm."""
    named: bool = False
    """The user named the run's workflow, so another workflow is offered beside it, never put in its place."""
    credited: list[str] = Field(default_factory=list)
    """The workflows the check credits for every result some workflow gives."""
    results: list[dict[str, Any]] = Field(default_factory=list)
    """Each result's quote, status and credited workflows."""
    unchecked: list[str] = Field(default_factory=list)
    """Request sentences the check did not read."""

    def run_failures(self, action: str, request_sha256: str) -> list[str]:
        """Why this verdict does not approve a run of `action` for the request hashed `request_sha256`."""
        failures = []
        if self.action != action:
            failures.append(f"the capability verdict was given for {self.action}, not {action}")
        if not self.request_sha256 or self.request_sha256 != request_sha256:
            failures.append("the capability verdict was given for a different request")
        if self.held or self.verdict not in APPROVING_RUN_VERDICTS:
            failures.append(f"the capability check did not approve this run ({self.verdict})")
        return failures
