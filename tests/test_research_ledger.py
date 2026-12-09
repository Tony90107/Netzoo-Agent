"""Phase 7.5 (2026-12-01): the research ledger records what runs established about the data, and R3 does not ask
an organism the user already stated for the same file. No model calls."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.contracts import TaskDecision  # noqa: E402
from netzoo_agent_core.lean import apply_rules  # noqa: E402
from netzoo_agent_core.memory import ledger  # noqa: E402
from netzoo_agent_core.run_manifest import write_run_manifest  # noqa: E402


@pytest.fixture
def counts(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER_ROOT", tmp_path / "ledger")
    path = tmp_path / "study" / "counts.tsv"
    path.parent.mkdir()
    path.write_text("gene\ts1\ts2\nTP53\t10\t20\n")
    return path


def _run(counts: Path, tmp_path: Path, request: str) -> None:
    decision = TaskDecision(action="normalize_expression", in_scope=True, should_execute=True, confidence=1,
                            reason="t", expression_file=str(counts), output_file=str(tmp_path / "n.tsv"))
    (tmp_path / "n.tsv").write_text("gene\ts1\ts2\nTP53\t1.0\t2.0\n")
    manifest = write_run_manifest(decision, action="normalize_expression", raw_output="", status="success",
                                  artifacts=[str(tmp_path / "n.tsv")], directory=tmp_path)
    ledger.record_run("alice", manifest, request)


def test_a_run_records_its_files_and_the_organism_the_user_stated(counts, tmp_path):
    _run(counts, tmp_path, f"Normalize {counts} with TMM.\nUser follow-up: They are human samples.")
    datasets = json.loads((tmp_path / "ledger" / "alice" / "datasets.json").read_text())
    entry = next(item for item in datasets.values() if str(counts) in item["paths"])
    assert entry["read_by"] == ["normalize_expression"]
    assert entry["organism"]["value"] == "human" and entry["organism"]["quote"] == "User follow-up: They are human samples."
    runs = (tmp_path / "ledger" / "alice" / "runs.jsonl").read_text().splitlines()
    assert json.loads(runs[0])["action"] == "normalize_expression"


def test_no_organism_is_inferred_from_patients_or_two_named(counts, tmp_path):
    _run(counts, tmp_path, f"Normalize {counts} for my 40 patients.")
    assert ledger.known_organism("alice", f"Build priors for {counts}") is None
    _run(counts, tmp_path, f"Normalize {counts}: human tumours, mouse xenograft controls.")
    assert ledger.known_organism("alice", f"Build priors for {counts}") is None


def test_r3_does_not_ask_an_organism_the_user_stated_for_this_file(counts, tmp_path):
    _run(counts, tmp_path, f"Normalize {counts}. These are human samples.")
    request = f"Normalize {counts} with SNAIL, then build motif and PPI priors with SPONGE for SOX2."
    known = {"organism": ledger.known_organism("alice", request)}
    form = {"steps": ["NORMALIZE-EXPRESSION", "SPONGE"], "decision": "DO", "settings": []}
    asked = apply_rules(request, form)
    assert asked.kind == "ASK" and "say whether they are human" in asked.question
    remembered = apply_rules(request, form, known=known)
    assert remembered.kind == "DO"
    assert any(rule.startswith("R3: organism human, as you stated on") for rule in remembered.rules)
    assert any(note.startswith("Organism: human, as you stated on") for note in remembered.notes)


def test_a_changed_file_is_a_new_entry(counts, tmp_path):
    _run(counts, tmp_path, f"Normalize {counts}. Human samples.")
    counts.write_text("gene\ts1\ts2\nTP53\t11\t20\n")
    assert ledger.known_organism("alice", f"use {counts}") is None
