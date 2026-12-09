"""An open choice between registered methods that give different results, as goal evidence (CLARIFY)."""
from __future__ import annotations

import re

from workflow_registry import OUTPUT_CAPABILITIES

from ..method_names import LIONESS_FAMILY, named_workflows, registered_workflows, workflows_in


def compared_workflows(words: str) -> list[str]:
    """The registered workflows the words name, in order, with a bare "LIONESS" read as one LIONESS-X version.

    "What is the difference between PANDA and LIONESS?" names the LIONESS family, which is no workflow, so the
    comparison fell back to all fourteen (2026-11-16 live). LIONESS is read as the version the other named methods
    point to: LIONESS-X when X is named ("PANDA and LIONESS" -> LIONESS-PANDA); else the one version whose network
    is what the other methods give or take ("SCORPION" gives, "PORCUPINE" takes, a TF-gene network: LIONESS-PANDA).
    miRNA versions only when the words say miRNA. No single version -> LIONESS is left out, never guessed.
    """
    known = registered_workflows()
    named = workflows_in(words)
    others = [name for name in named if name in known]
    mirna = bool(re.search(r"\bmi(?:cro)?-?RNAs?\b", words or "", re.I))
    picked: list[str] = []
    for name in named:
        if name in known:
            picked.append(name)
            continue
        if name != LIONESS_FAMILY or not others:
            continue
        versions = sorted(named_workflows(LIONESS_FAMILY))
        direct = [f"{LIONESS_FAMILY}-{other}" for other in others if f"{LIONESS_FAMILY}-{other}" in known]
        if not direct:
            networks = {item for other in others for item in (
                OUTPUT_CAPABILITIES[known[other]].artifact_type, *OUTPUT_CAPABILITIES[known[other]].input_artifacts)}
            direct = [version for version in versions
                      if OUTPUT_CAPABILITIES[known[version]].artifact_type in networks
                      and (mirna or "mirna_regulation" not in OUTPUT_CAPABILITIES[known[version]].selection_tags)]
        if len(direct) == 1:
            picked.append(direct[0])
    return list(dict.fromkeys(picked))


