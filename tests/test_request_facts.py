"""ROUND-03 (collab/ROUND-03-PLAN.md): the request's counts and settings as one record the checks and the run cite.

Each test gives the capability check one reading and looks at the record: a value written in several places is one
fact read several times, different data objects stay apart, a total is code's own value with its parts, the result
cites what it was judged on, and the run's controls name the facts they came from. The result checks themselves are
unchanged (979 recorded readings rebuilt identically, `docs/research-log/request-facts-round03-2026-10-20`).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from test_method_conditions import _ask  # noqa: E402


def _facts(check, prop):
    return [fact for fact in check.facts if fact.property == prop]


LIVER = "We have 40 liver samples. Build one PANDA network for the 40 liver samples."


C45 = ("I don't remember whether the proteomics we got back is the 200-protein targeted panel or the 2,000-protein "
       "discovery panel.")


def test_recordings_from_before_round03_load_without_facts():
    from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement

    check = CapabilityCheck.model_validate({"requirements": [{"quote": "x", "kind": "result",
                                                              "status": "available"}]})
    assert check.facts == [] and check.fact_conflicts == []
    assert CheckedRequirement.model_validate({"quote": "x", "kind": "result", "status": "available"}).fact_ids == []


# --- ROUND-04: reading shape 2 -- counts and settings once, for the request, scoped to the results ---------------

_ASK_ONLY = ("settings", "sample_count", "sample_count_quote", "feature_counts")


def _ask2(*args, **kwargs):
    return {key: value for key, value in _ask(*args, **kwargs).items() if key not in _ASK_ONLY}


def _samples(count, quote, applies_to=None):
    return {"count": count, "quote": quote, "applies_to": applies_to}


def _features(count, quote, belongs_to="", applies_to=None):
    return {"count": count, "quote": quote, "belongs_to": belongs_to, "applies_to": applies_to}


def _setting(name, quote, value, applies_to=None):
    return {"name": name, "quote": quote, "value_quote": value, "applies_to": applies_to}


TF = dict(scale="whole_cohort", regulator_kinds=["tf"])
GROUPS = "Build one PANDA network for the 12 hypoxia samples. Build another PANDA network for the 15 normoxia samples."
HYPOXIA = "Build one PANDA network for the 12 hypoxia samples"
NORMOXIA = "Build another PANDA network for the 15 normoxia samples"


# --- ROUND-05: reading shape 3 -- shape 1, with each setting's description sent once -------------------------------

