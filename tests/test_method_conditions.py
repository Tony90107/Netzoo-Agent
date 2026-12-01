"""M1 steps 2-3 (2026-10-14): the method, settings and data size an ask states decide which workflow can give it.

Final acceptance a24b: each negative below was read as asking for a result some workflow gives, and was credited to
it, although the workflow cannot run the way the request asks. Each test gives the check the reading recorded in a24b
(`.worktrees/netzoo-final-live`) plus the typed method fields M1 adds, with its paired positive, which must stay
available. N35 (PUMA driven by miRNA expression) moved to M2 by the user's decision.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


PLAIN = {"scale": "unstated", "omics_layers": 0, "data_unit": "bulk_samples", "regulator_kinds": [],
         "needs_sign": False, "input_network": "none", "group_membership": "not_about_groups",
         "time_model": "not_dynamic", "spatial": "not_spatial", "asked_as": "request"}


def _ask(quote, delivered=(), not_by=(), *, named="none", named_quote="", settings=(), samples=None,
         samples_quote="", features=(), **attrs):
    return {**PLAIN, **attrs, "quote": quote, "delivered_by": list(delivered), "not_by": list(not_by),
            "named_method": named, "named_method_quote": named_quote,
            "settings": [{"name": name, "quote": quote_, "value_quote": value} for name, quote_, value in settings],
            "sample_count": samples, "sample_count_quote": samples_quote,
            "feature_counts": [{"count": count, "quote": words} for count, words in features]}


def _result(check):
    [result] = check.results()
    return result


# --- N11 / K06: a setting the workflow does not have, and settings it has -----------------------------------------

N11 = ("Run OTTER with an L1 sparsity penalty of 0.1 so that most TF-gene edges are exactly zero; motif, PPI and "
       "expression for 64 samples are attached.")


K06_TURN2 = "Please give it to me as an edge list, with fixed lambdas of 0.2 and 0.6."


# --- MX05: a workflow that takes no settings at all ---------------------------------------------------------------

MX05 = ("Please fit GIRAFFE to our 45 pancreatic islet samples with the motif prior and PPI we sent, but set its "
        "regularisation lambda to 0.5 instead of the default.")


# --- N36 / its pair: a named model that is not registered ---------------------------------------------------------

N36 = "Can you infer TF activities for our 70 samples with the TIGER Bayesian model specifically?"


# --- N12 / MX18 / P09: a LIONESS version that is not registered ---------------------------------------------------

N12 = "Can we get one OTTER network per sample, LIONESS-style, for our 50 kidney biopsies?"
N12_ASK = dict(asked_as="question", scale="per_sample", regulator_kinds=["tf"], input_network="gene_gene")


# --- N13 / P20: too few samples -----------------------------------------------------------------------------------

N13 = ("We have exactly two RNA-seq samples, one per patient, and want a sample-specific co-expression network for "
       "each of the two.")
PER_SAMPLE_COEXPRESSION = ["lioness_coexpression.per_sample_networks", "bonobo.per_sample_networks"]


# --- N22 / P19: the LIONESS-DRAGON cap ----------------------------------------------------------------------------

N22 = "Run LIONESS-DRAGON on all 20,000 genes and 800 proteins for our 300 patients and keep every per-patient network."


# --- what the code keeps of a reading ---------------------------------------------------------------------------


# --- live m1a: the request's own method and settings, and what each setting means ----------------------------------

F1 = ("Can you run PANDA with its alpha update rate set to 0.25 on our 60 lung samples? Expression, motif prior and "
      "PPI are ready.")


def test_boolean_words_the_user_writes_are_read():
    from netzoo_agent_core.workflow_conditions import boolean_value

    for words, quote, expected in (("false", "", False), ("without", "without sparsification", False),
                                   ("don't", "don't sparsify", False), ("turned off", "sparsify", False),
                                   ("no thanks", "sparsify", False), ("with no", "with no sparsification", False),
                                   ("yes", "", True), ("turned on", "", True), ("", "sparsify the networks", True),
                                   ("", "without sparsification", False), ("", "do not save p-values", False),
                                   ("yes, turn it off", "", None), ("sparse-ish", "", None), ("", "", None)):
        assert boolean_value(words, quote) is expected, (words, quote)


