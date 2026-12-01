"""A copied data description is not a checked count or a requested output."""
from __future__ import annotations

import json
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


def _record(key):
    return json.loads((Path(__file__).parent / "fixtures/reading_coverage" / f"{key}.json").read_text())


