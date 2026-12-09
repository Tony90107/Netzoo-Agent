"""Phase 8 (2026-12-01): the workflow specs agree with the Python registry, preparation steps included."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import workflow_specs  # noqa: E402


def test_every_spec_agrees_with_the_registry():
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "workflow_specs.py"), "--check"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
    assert "workflow specs: OK" in result.stdout


def test_a_preparation_spec_that_disagrees_is_reported(tmp_path, monkeypatch):
    (tmp_path / "workflows" / "preparation").mkdir(parents=True)
    for path in (ROOT / "workflows" / "preparation").glob("*.yaml"):
        spec = yaml.safe_load(path.read_text())
        if spec["action"] == "build_priors":
            spec["defaults"]["genome_assembly"] = "hg19"
        (tmp_path / "workflows" / "preparation" / path.name).write_text(yaml.safe_dump(spec))
    monkeypatch.setattr(workflow_specs, "ROOT", tmp_path)
    problems = workflow_specs.preparation_problems()
    assert len(problems) == 1 and problems[0].startswith("sponge.yaml: defaults is")
    assert "'genome_assembly': 'hg19'" in problems[0] and "'genome_assembly': 'hg38'" in problems[0]
