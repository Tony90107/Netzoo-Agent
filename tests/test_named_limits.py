"""ROUND-18: a result naming a registered workflow that nothing was credited to still says why that workflow cannot
run as asked, from its own contract (live 2026-10-21 H40, C08: "not matched to any registered workflow")."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))



H40 = ("I'd like GIRAFFE run on 75 AML samples with a custom learning rate of 0.001, 5,000 iterations and a heavier "
       "weight on the PPI term in the loss - with the defaults it seemed to stop before the TF activities stabilised.")


