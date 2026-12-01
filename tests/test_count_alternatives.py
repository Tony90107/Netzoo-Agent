"""Core decision spec, phase 5b (section 13.3): a count the request gives as candidates, judged in code.

Rounds p2-p4c C45: "I don't remember whether the proteomics we got back is the 200-protein targeted panel or the
2,000-protein discovery panel" was asked about the data's format; the LIONESS-DRAGON size limit decides it, and code
can judge each candidate. m3 U06 ("whether 20 or 200 genes remain for the 40 samples") is COBRA's relation.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))


from netzoo_agent_core.contracts import TaskDecision  # noqa: E402

TASK = ("We want a separate miRNA-protein partial-correlation network for each of our 50 patients, from 300 serum "
        "miRNAs and a plasma proteomics panel. I don't remember whether the proteomics is the 200-protein targeted "
        "panel or the 2,000-protein discovery panel.")
NETWORKS = "a separate miRNA-protein partial-correlation network for each of our 50 patients"
PANELS = "the 200-protein targeted panel or the 2,000-protein discovery panel"
KEY = "lioness_dragon.per_sample_networks"


def _alternative(quote=PANELS, values=(200, 2000), of="features"):
    return {"of": of, "quote": quote, "values": list(values)}


def _decision(check, fact_check=None):
    return TaskDecision(action="no_tool", in_scope=True, should_execute=False, confidence=0.9, reason="r",
                        capability_check=check, fact_check=fact_check)


