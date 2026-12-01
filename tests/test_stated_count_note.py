"""Log 195: form B quotes a sample count the request gave, and maps it to nothing.

The user decided on 2026-09-26 that a count ("about 400 tumour samples") is
not converted to cohort_size:few/many; the agent asks. Form B then asked
"About how many samples do you have?" of a user who had just said.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()
TIE = ["run_lioness_coexpression", "run_bonobo"]


