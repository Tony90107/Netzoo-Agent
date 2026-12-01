"""Check failures and unread settings must not turn into successful approvals."""
from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement


DOUBT = "I don't know whether my values were centered"
TASK = "Run BONOBO. " + DOUBT + "."


def available(**extra):
    return CapabilityCheck(requirements=[CheckedRequirement(
        quote="Run BONOBO", kind="result", status="available", delivered_by=["bonobo.per_sample_networks"])], **extra)


