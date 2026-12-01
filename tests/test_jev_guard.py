"""The Jev guard (jev-shadow-2026-10-27/PLAN-FRESH.md): off by default, only turns an action into a question."""

from __future__ import annotations

import sys
from concurrent.futures import Future
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from netzoo_agent_core.contracts.core_decision import ClarifyNeed, CoreDecision  # noqa: E402

TASK = ("Run PANDA on expr.tsv with motif.tsv and ppi.tsv. I can't remember whether expr.tsv is the filtered "
        "export or the raw counts. Save it to out.tsv.")


def do(kind="DO", basis="run"):
    return CoreDecision(kind=kind, basis=basis, workflows=["PANDA"])


def read(kind, confidence=0.9, **extra):
    return {"kind": kind, "confidence": confidence, **extra}


def clarify():
    return ClarifyNeed(question="Which result?")


def done(value):
    future = Future()
    future.set_result(value)
    return future


def failed(exc):
    future = Future()
    future.set_exception(exc)
    return future


# ANSWERS.md: the contract line a Jev question quotes, and the user's answer read against it.

def _question(contract="An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff"):
    return {"what": "jev:data_property", "status": "asked", "question": "Before I go ahead ...",
            "user_quote": "I can't remember whether it is the raw matrix or the COBRA matrix.",
            "workflows": ["LIONESS-PANDA"], "labels": {"contract": contract}}


def test_the_pending_question_keeps_the_contract_line():
    from netzoo_agent_core.engine.task_updates import _pending

    core = {"kind": "ASK", "facts": [{"question": "q", "user_quote": "u", "workflows": ["PANDA"],
                                      "depends_on": "jev:input_exists", "contract_quote": "PANDA consumes ..."}]}
    assert _pending(core)[0].labels == {"contract": "PANDA consumes ...", "workflow": "PANDA"}
    core["facts"][0]["depends_on"] = "jev:count"
    core["facts"][0]["contract_quote"] = ""
    assert _pending(core)[0].labels == {}


# LINKS.md step 4: a CLARIFY whose request names one workflow's result becomes a confirm of that result.


# PLAN-J2.md step 1'': typed data checks on a DO turn it into a confirm, never a decline.


# j4 S32 (jd1 live): the decline after a confirmed data fact read 'about "". the workflow's contract:
# "SAMBAR incompatible_input_artifacts: expression_matrix"'.

def test_typed_fields_are_said_as_plain_sentences_and_prose_stays_quoted():
    from netzoo_agent_core.interpretation.ask_facts import contract_clause

    assert contract_clause("SAMBAR", "SAMBAR incompatible_input_artifacts: expression_matrix") \
        == "SAMBAR's contract lists expression_matrix among the inputs it cannot take"
    assert contract_clause("CONDOR", "CONDOR input_artifacts: regulatory_network") \
        == "CONDOR's contract takes only regulatory_network as input"
    line = "An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff"
    assert contract_clause("LIONESS-PANDA", line) == f'LIONESS-PANDA\'s contract: "{line}"'


# jev-confirm-2026-10-28 (j4 S35): a natural reply to the data confirm that the code cannot bind.

def _waiting():
    return {"what": "jev:condition", "status": "asked", "user_quote": "",
            "question": "Before I go ahead, please confirm: is the data you will use a gene-by-gene co-expression "
                        "matrix? (yes or no)", "workflows": ["LIONESS-PANDA"],
            "labels": {"contract": "An aggregate COBRA adjusted co-expression artifact is not a direct LIONESS handoff",
                       "workflow": "LIONESS-PANDA"}}


# agent-answer-anchor aa1: on an answer turn the latest message is "Previous NetZoo goal: ...\nUser follow-up: ...";
# the guard reads and quotes only the reply.


# reply-states-data-2026-11-18 (j11 C08 x4, S35 x2, J20): the user's reply to the task's own question states the data
# the typed contract field rules out; it declines on that turn instead of a yes/no confirm of the same words.

C08_REPLY = "She meant cohort_somatic_calls.csv, the mutation calls."
C08_TYPED = {"violated": "LIONESS-PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "LIONESS-PANDA",
             "sentence": f"User follow-up: {C08_REPLY}", "data": ["mutation_matrix", 1.0]}
WAITING = {"task_id": "t", "goal": "g", "turns": 1, "facts": [],
           "pending": [{"what": "LIONESS-PANDA", "status": "asked", "source": "agent",
                        "question": "Is the patient matrix you want to use the cohort_rnaseq_tpm.tsv file?"}]}


def lioness():
    return CoreDecision(kind="DO", basis="results_given", workflows=["LIONESS-PANDA"])


# repeat-questions-2026-11-18: data the request states plainly is not confirmed back (r1/r2 B2).

B2_SENTENCE = ("I want a TF-to-gene network for each of our 50 patients with LIONESS-PANDA, but the only data we have is "
               "a somatic mutation matrix (patients by genes), plus the motif prior and PPI file.")
B2_TYPED = {"violated": "LIONESS-PANDA incompatible_input_artifacts: mutation_matrix", "workflow": "LIONESS-PANDA",
            "sentence": B2_SENTENCE, "data": ["mutation_matrix", 0.98]}


