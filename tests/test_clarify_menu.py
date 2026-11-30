"""clarify-menu-2026-11-01: every capability-sheet produce entry is in exactly one result family; at most eight
families. (The CLARIFY card that showed them as buttons, NETZOO_CLARIFY_MENU, was never switched on and was removed
2026-11-30.)"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.capability_sheet import sheet_entries  # noqa: E402
from netzoo_agent_core.capability_sheet import result_families  # noqa: E402
from netzoo_agent_core.interpretation.result_families import families  # noqa: E402
from netzoo_agent_core.reply_cards.contracts import MAX_OPTIONS  # noqa: E402

def test_every_produce_entry_in_exactly_one_family():
    produced = {e.id for e in sheet_entries().values() if e.kind == "produces"}
    listed = Counter(entry for item in families() for entry in item["entries"])
    assert set(listed) == produced and set(listed.values()) == {1}
    assert len(result_families()) <= MAX_OPTIONS and all(item["entries"] for item in families())
    workflows = {w for item in families() for w in item["workflows"]}
    assert workflows == {e.workflow for e in sheet_entries().values() if e.kind == "produces"}


def test_the_sheet_rejects_a_produces_entry_without_a_family(tmp_path):
    import pytest

    from netzoo_agent_core.capability_sheet import load_sheet

    partial = tmp_path / "sheet.yaml"
    partial.write_text(
        "result_families:\n  - {key: f, text: a network}\n"
        "workflows:\n  PANDA:\n    action: run_panda\n    produces:\n"
        "      - {id: p.x, result: A network., source: paper, granularity: aggregate}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="needs a family"):
        load_sheet(partial)
