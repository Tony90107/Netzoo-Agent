"""Verdict layer step 2b: a choice among results the user names but has not made waits for them.

Feasibility eval F43 ("I cannot tell if I mean their activity or their network wiring. Help me choose before planning
anything.") was refused (10-12) or answered with every regulatory workflow (10-13). Log 416's G0: a methods question
("should we use LIONESS or BONOBO?") must not become a result choice -- here the model types it, no string is matched.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


F43 = ("Some regulators seem different between patients. I cannot tell if I mean their activity or their network "
       "wiring. Help me choose before planning anything.")
METHODS = "For per-sample co-expression networks of 50 samples, should we use LIONESS or BONOBO?"


def _ask(quote, delivered, **attrs):
    return {"quote": quote, "delivered_by": list(delivered), "not_by": [], "scale": "per_sample", "omics_layers": 0,
            "data_unit": "not_stated", "regulator_kinds": ["tf"], "needs_sign": False, "input_network": "none",
            "group_membership": "not_about_groups", "time_model": "not_dynamic", "spatial": "not_spatial",
            "asked_as": "request", **attrs}


ACTIVITY = _ask("their activity", ["giraffe.tf_activity"])
WIRING = _ask("their network wiring", ["lioness_panda.per_sample_networks"])


