"""Verdict layer step 2: a result that waits on a fact the user said they do not know.

Blind set heldout416b (2026-10-12, independent writer): of 10 requests whose result was clear but a deciding property
of the data was unknown to the user ("I never checked whether its nodes are regulators plus genes, or genes only";
"its columns could be individual cells from a 10x run or ordinary bulk libraries"), none was asked about: most were
given a workflow, and the feasibility eval refused F46 ("CONDOR ... gene-gene or TF-gene, I am not sure").

The model only reads what the user says they do not know, typed to a dimension code already compares with the sheet
(`contracts.capability_check.UnknownAbout`). Code decides whether it matters: the result's workflows are fitted once
per value of that dimension (`capability_check._fitting`); only when the fits differ does the result wait on it
(status `needs_fact`), so an unknown that changes nothing is never asked about. Such a turn selects, refuses and runs
nothing, and asks one question per fact, with what each answer leads to.
"""

from __future__ import annotations


from ..capability_sheet import entry

__all__ = ["DIMENSIONS", "FILE_CHECKED", "file_checked",]

# dimension: (what it is about, the question, ((value, label), ...)); a value is set on the ask's typed attributes.
DIMENSIONS = {
    "sample_count": ("how many independent samples are available",
                     "How many independent biological samples are available for this result?", ()),
    "mutation_origin": ("whether the variants are somatic or germline",
                        "Are these acquired somatic mutations, or inherited germline variants?",
                        (("somatic", "somatic mutations"), ("germline", "germline variants"))),
    "value_type": ("whether the measurements are continuous or binary",
                   "Are the omics measurements continuous values, or binary indicators?",
                   (("continuous", "continuous measurements"), ("binary", "binary indicators"))),
    "mirna_driver": ("what must drive the miRNA links",
                     "Should miRNA links use a target prior and miRNA list, or must they be estimated from measured miRNA expression?",
                     (("target_prior", "a target prior and miRNA list"), ("measured_expression", "measured miRNA expression"))),
    "sample_alignment": ("whether the tables' sample IDs align",
                         "Do both tables identify the same biological samples with matching sample IDs?",
                         (("same_samples", "matching sample IDs"), ("different_samples", "different sample IDs"))),
    "data_unit": ("whether each unit of your data is a single cell or a bulk sample",
                  "Is each sample in your data a single cell, or a bulk sample (a tissue, a patient, a cell line, or "
                  "cells pooled into a pseudo-bulk profile)?",
                  (("bulk_samples", "bulk samples"), ("single_cells", "single cells"))),
    "input_network": ("whether your network links regulators to genes or genes to genes",
                      "Does your network link regulators (such as TFs) to their target genes, or genes to genes?",
                      (("regulator_gene", "regulators to genes"), ("gene_gene", "genes to genes"))),
    "samples_matched": ("whether the omics tables come from the same samples",
                        "Were the different omics tables measured on the same samples?",
                        (("same_samples", "the same samples"), ("different_samples", "different samples"))),
    "regulator_kinds": ("whether your regulators include miRNAs",
                        "Do your regulators (or your prior) include miRNAs, or TFs only?",
                        (("tf", "TFs only"), ("tf+mirna", "TFs and miRNAs"))),
    "omics_layers": ("how many omics data types you have",
                     "How many omics data types do you have?",
                     (("2", "two"), ("3", "three or more"))),
    "scale": ("whether you want one result for all samples or one per sample",
              "Do you want one result for all your samples together, or one per sample?",
              (("whole_cohort", "one for all samples"), ("per_sample", "one per sample"))),
    # jev-overlap-2026-10-27: asked only when Jev finds no overlap in the words of a result typed several_groups.
    # The two labels share no word, so a reply naming one binds in code (`task_updates.bind_answers`).
    "group_membership": ("whether one item may belong to several groups at once",
                         "Should each gene, regulator or sample belong to one group only (one group each), or may one "
                         "belong to several groups at once?",
                         (("one_group", "one group each"), ("several_groups", "several groups at once"))),
    # jev-forms-2026-10-27: asked only when Jev finds the form unasked in the words of a result typed with it.
    "time_model": ("whether the result must model change from one time point to the next",
                   "Do you want results for each time point that can be compared (each time point separately), or a "
                   "model of how the system changes from one time point to the next (a dynamic model)?",
                   (("not_dynamic", "each time point separately"), ("dynamic", "a dynamic model"))),
    "spatial": ("whether the result must use where samples sit in space",
                "Should each sample be modelled on its own (each sample on its own), or must the result use where "
                "samples sit in space and which are neighbours (spatial neighbours)?",
                (("not_spatial", "each sample on its own"), ("uses_neighbors", "spatial neighbours"))),
}


FILE_CHECKED = {
    "sample_alignment": ("same_samples", frozenset({"run_dragon", "run_lioness_dragon"}),
                        "before it runs, {names} checks that both tables list exactly the same sample IDs and pairs their "
                        "rows by ID, so their order does not matter; unequal IDs stop the check. Matching IDs do not "
                        "establish biological identity: the tables must actually describe the same samples"),
}
"""File alignment can be checked; biological identity cannot be inferred from matching identifiers.

dimension: (the value the check confirms, the workflows whose input check settles it, what the reply says). Every
multi-omic workflow loads its layers with `data.dragon.load_and_align_dragon_layers`, which requires exactly the same
sample IDs and reorders layer 2 to layer 1 by ID. Feasibility eval F41 ("I do not know whether their columns are in the
same sample order") was asked "Were the different omics tables measured on the same samples?" -- a question the
files answer, about an order that never matters. Node roles (CONDOR) are not here: its input check only warns when
source and target IDs overlap, so a gene-gene network would still run, and B03 is still asked.
"""


def file_checked(about: str, outcomes: dict[str, list[str]]) -> bool:
    """Whether every workflow the confirmed value leads to settles `about` from the files before it runs."""
    if about not in FILE_CHECKED:
        return False
    value, actions, _note = FILE_CHECKED[about]
    keys = outcomes.get(value) or []
    return bool(keys) and all(entry(key).action in actions for key in keys)


def _typed(about: str, value: str):
    if about == "regulator_kinds":
        return list(value.split("+"))
    if about in ("omics_layers", "sample_count"):
        return int(value)
    return value


def _workflows(keys: list[str]) -> str:
    names = list(dict.fromkeys(entry(key).workflow for key in keys))
    if not names:
        return "no registered workflow gives this"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _question(item) -> str:
    if getattr(item, "by_code", False):
        from .count_alternatives import count_question

        return count_question(item)
    if item.depends_on == "choice":
        options = [f'"{option}"' for option in item.outcomes]
        listed = options[0] if len(options) == 1 else ", ".join(options[:-1]) + " or " + options[-1]
        return f"Which result do you want: {listed}?"
    if item.depends_on == "network_given":
        return f"Do you already have {_network(item)} for {_workflows(item.outcomes.get('has', []))} to run on?"
    return DIMENSIONS[item.depends_on][1]


def _network(item) -> str:
    """The network a `network_given` wait is about, in the sheet's words."""
    inputs = [entry(key).inputs[0] for key in item.outcomes.get("has", []) if entry(key).inputs]
    return inputs[0] if inputs else "an existing network"


"""layer-count-features-2026-10-29: no request has ten or more omics data types; layer-count candidates that large are
feature counts (17 recorded readings, smallest 96: "150 or 400 metabolites", "250-gene or 2,000-gene panel")."""


