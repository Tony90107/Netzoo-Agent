"""Log 238: a file the request names for one role but that is another by content.

Blind case 10 says "this expression matrix, data/blind-tests/case-1/expression.tsv";
by content that file is the TF-motif prior. Since b670faa a selected role is
never given another file, so discovery found nothing and the reply said the
gene-gene workflows "need only the input you named". The reply now says where
the named file belongs by content, and still offers no replacement for it.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(Path(__file__).parents[1]).load()
AGGREGATE_TIE = ["run_panda", "run_otter", "run_giraffe"]
#: Case 10's folder: every name is another file's content.
MISNAMED = {"expression.tsv": "motif-panda.tsv", "motif.tsv": "ppi.tsv", "ppi.tsv": "expression.tsv"}


def _task(written: str) -> str:
    return f"All I have is this expression matrix, {written}expression.tsv. Build me a network and let's see."


