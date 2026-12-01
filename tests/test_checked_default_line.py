"""checked-default-line-2026-10-28: the tie question's default line keeps only check-credited workflows."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


QUESTION = ("These all fit; to choose, tell me: (1) Is the network large enough that memory or runtime is a concern? "
            "(yes → OTTER) If none of these applies: PANDA, LIONESS-PANDA.")


