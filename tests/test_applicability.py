"""Each listed workflow judged against the request's data (plan item 4, Log 380).

The registry says what a workflow needs; the request's side is the data-facts
reading (a model call whose quotes are verified). Where it has read a kind,
no word list may overrule it: Log 373 read "no transcription factor motifs"
as having them, and Log 378 B3-1 asked about priors after "no other data".
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace


sys.path[:0] = [str(Path(__file__).parents[1] / "scripts"), str(Path(__file__).parent)]


NO_MOTIFS = ("We profiled 72 maize inbred lines by RNA-seq, but no transcription factor motifs or protein "
             "interaction network exist for this species. We want one TF network per line.")
NO_OTHER = ("We have bulk RNA-seq from 60 tumors, 30 responders and 30 non-responders, and no other data. "
            "We want each tumor's regulatory network.")
F3 = ("We have nasal brushing RNA-seq from 40 asthmatic and 40 healthy children. We want to know which "
      "transcription factors change their regulatory activity between the groups.")
DATABASES = ("We have lung RNA-seq from 35 patients plus JASPAR binding-site scans of promoters and the STRING "
             "database for human proteins. We want each patient's TF-gene network.")


def facts(priors, mirna="unstated", priors_quote="", mirna_quote=""):
    return {"source": "model", "priors": priors, "priors_quote": priors_quote,
            "mirna": mirna, "mirna_quote": mirna_quote}


def statuses(made):
    return {item.action: item.status for item in made.applicability}


# --- the reading replaces the wording, for the kinds it read ---------------------


# --- what the user sees ----------------------------------------------------------

def _paragraph(text):
    return next((p for p in text.split("\n\n") if p.startswith("**What your data allows.**")), None)


# --- routing asks once, after routing, and only when it can matter ---------------

def _quiet():
    return SimpleNamespace(recorder=SimpleNamespace(append=lambda *args: None))


# --- the pick follows the data, not just the input format ------------------------


# --- Log 381: mentioned data, per-reading replies, unanswerable questions, fallbacks ---

ADVISOR = ("My advisor says we will need a TF motif prior; we have RNA-seq from 30 sheep livers, fed or fasted. "
           "Which transcription factors change their targets with fasting?")


PREDICT = ("We have bulk RNA-seq of 60 colon biopsies. Could these profiles predict which patients relapse?")
PREDICTION_ONLY = {"design": None, "design_quote": "",
                   "claims": [("prediction", "predict which patients relapse")]}


