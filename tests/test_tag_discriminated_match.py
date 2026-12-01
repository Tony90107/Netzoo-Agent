"""A registry tag may break a tie the scientific dimensions left standing.

`selection_tags` is defined by the contract, asked for by the prompt and checked
by the evidence validator, and the matcher never read it: `grep` found the name
nowhere under routing/. On a stronger model that became visible as a stable
failure -- one prompt expressed its only discriminator as a tag rather than as a
regulator role, and two equally compatible capabilities stayed tied with no
action at all, three trials out of three.

The contract also says tags "do not select or authorize a workflow by
themselves". So the rule tested here only chooses among candidates the stated
dimensions have already qualified, and can only shrink that set.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


MIRNA_TASK = (
    "PANDA worked for our old aggregate TF analysis. With the current expression "
    "matrix and miRNA, motif and PPI priors, which workflow would estimate a "
    "separate miRNA-to-gene regulatory network for every patient? Please explain "
    "the choice only."
)
TF_TASK = (
    "Previously I used SAMBAR for somatic mutations. That analysis is finished. "
    "Now I have a gene expression matrix, TF motif priors and PPI data. Which "
    "workflow can infer a separate TF-to-gene regulatory network for each "
    "patient? Advice only."
)


