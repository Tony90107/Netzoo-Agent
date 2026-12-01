"""A run request whose other named workflows only name its input is still one named run (2026-11-06)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from workflow_registry import ACTION_DEFINITIONS  # noqa: E402

WORKFLOWS = dict.fromkeys(ACTION_DEFINITIONS)
# Live 2026-11-06 (gpt-4o-mini): the semantic interpreter failed validation twice on this request, and the turn
# ended in "Did you mean PORCUPINE's result?" because two labels (PORCUPINE, LIONESS-PANDA) were named.
PORCUPINE = ("Run PORCUPINE on the LIONESS-PANDA networks /data/porc/lioness_panda_network.txt "
             "with pathways /data/porc/pathways.gmt.")


