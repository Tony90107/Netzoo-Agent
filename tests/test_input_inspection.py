"""Log 154: advice from the *contents* of a folder the user named, not its file names."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
TOY = ROOT / "data" / "lioness-toy"
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.contracts.outcomes import OutcomeHypothesis, RequestedOutcome  # noqa: E402

TIE = ["run_lioness_panda", "run_lioness_puma"]
AUTHORITY = ("action", "should_execute", "capability_match_status", "matched_actions")


def _decision(**update) -> TaskDecision:
    outcome = RequestedOutcome(operation="infer", artifact_type="regulatory_network",
                               granularity="sample_specific")
    fields = dict(
        action="no_tool", in_scope=True, should_execute=False, intent_type="answer_question",
        confidence=1.0, reason="guidance", requested_outcome=outcome,
        outcome_hypotheses=[OutcomeHypothesis(outcome=outcome, confidence=0.9)],
        hypothesis_actions=list(TIE), capability_match_status="ambiguous",
        clarification_question="Which regulator type should the network model?",
    )
    fields.update(update)
    return TaskDecision(**fields)


def _folder(root: Path, files: dict[str, str]) -> str:
    """files maps the name to write -> the toy file whose content it gets."""
    folder = root / "data" / "study"
    folder.mkdir(parents=True)
    for name, source in files.items():
        shutil.copy(TOY / source, folder / name)
    return "data/study/"


def _task(written: str) -> str:
    return f"{written} has my data. I want per-patient TF networks."


PANDA_SET = {"expression.tsv": "expression.tsv", "motif.tsv": "motif-panda.tsv", "ppi.tsv": "ppi.tsv"}


CASE_5 = {"expression.tsv": "expression.tsv", "prior.tsv": "prior-puma.tsv",
          "ppi.tsv": "ppi.tsv", "mirna.txt": "mirna.txt"}
MIXED_TIE = ["run_panda", "run_puma", "run_otter", "run_giraffe"]


def _case_5_task(written: str) -> str:
    return (f"My prior regulatory table ({written}prior.tsv) also has small RNAs, listed in "
            "mirna.txt. Use the expression and PPI files in the same folder.")


