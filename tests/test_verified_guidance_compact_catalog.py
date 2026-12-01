"""An `unknown` reading with a recommended workflow renders from the compact catalog.

heldout12 b12 (Log 404), candidate MN3-3, "Why does OTTER need a PPI network as well as expression
data?": the semantic interpreter failed, the outcome stayed `unknown`, the registry intent still
recommended OTTER, and the reply crashed with KeyError 'accepted_input_modalities' -- the compact
catalog keeps only the capability keys a conceptual comparison needs.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402

POLICY = ProjectPolicyLoader(ROOT).load()


