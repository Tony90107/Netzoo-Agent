"""Log 219: a LIONESS or GIRAFFE reply names the other per-sample reading and the difference.

TEST_PROMPTS Case 4 ("each person's per-TF regulatory strength over its
targets ... survival"): per-sample out-degree from LIONESS-PANDA measures
wiring, GIRAFFE's TFA measures activity, and either is acceptable; what loses
marks is giving one path without saying how the two readings differ. Case 4
and its variants were answered with one exact workflow in 10 of 12 trials
(Log 201), and those replies named only that workflow.
"""

from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()


