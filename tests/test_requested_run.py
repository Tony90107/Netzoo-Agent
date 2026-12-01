"""Verdict layer step 1: a run the user asked for is decided after the final verdict, not lost to guidance.

r17 (run17 = heldout17 as run commands): 23 of 32 supported run commands were answered as guidance -- the text gate
wanted the workflow's name or a listed verb, or routing fell back and the check credited one workflow only afterwards.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402

PL6 = ("Compute now: from the bulk RNA-seq of 12 patient biopsies, which is all we have, produce sample-specific gene "
       "co-expression networks with a p-value for each edge.")
PI1 = "Set this up and run it: build one network of how TFs and miRNAs regulate genes in our 70 samples."
PL9 = ("Please run this: using the mutation calls for 190 ovarian tumors plus gene lengths, cancer genes and pathway "
       "sets, derive subtypes from pathway mutation scores.")
QUESTION = "Which tool groups patients from somatic mutations using gene length normalization?"


def _ask(quote, delivered, asked_as="request"):
    return {"quote": quote, "delivered_by": list(delivered), "not_by": [], "scale": "unstated", "omics_layers": 0,
            "data_unit": "not_stated", "regulator_kinds": [], "needs_sign": False, "input_network": "none",
            "group_membership": "not_about_groups", "time_model": "not_dynamic", "spatial": "not_spatial",
            "asked_as": asked_as}


def _decision(check, matched, **update):
    fields = {"capability_match_status": "exact", "execution_requested": True, **update}
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="guidance",
                        matched_actions=matched, capability_check=check, **fields)


def _reply(text, kind):
    from netzoo_agent_core.contracts import AIMessage

    return {"messages": [AIMessage(content=text)], "reply_kind": kind}


def _tie(**update):
    fields = {"capability_match_status": "ambiguous", "hypothesis_actions": ["run_lioness_coexpression", "run_bonobo"],
              "execution_requested": True, **update}
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="r", **fields)


