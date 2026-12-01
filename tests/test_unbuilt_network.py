"""ROUND-22 (R22-A): a CONDOR the request names, with no network given, is not available as asked unless the request
also names the workflow that builds the network first."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.contracts.capability_check import CapabilityCheck, CheckedRequirement  # noqa: E402

H27 = ("I need CONDOR run directly on rnaseq_tpm.tsv (genes by 48 samples) so I get gene communities without building "
       "any network first.")
L48 = ("Run CONDOR right away on counts/brain_rnaseq_counts.tsv to get gene communities. We haven't built any network "
       "yet.")


def _check(network="none", named="CONDOR", ruled_out=None, quote="CONDOR run directly on rnaseq_tpm.tsv", **check):
    row = CheckedRequirement(quote=quote, kind="result", status="available",
                             delivered_by=["condor.communities"], attrs={"input_network": network},
                             method={"named": named, "named_quote": named} if named else {})
    return CapabilityCheck(requirements=[row], ruled_out=ruled_out or {}, **check)


