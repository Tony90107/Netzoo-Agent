"""Core decision spec, phase 4a (section 12.2): a contract limit a request can decide is checked at request level.

Round p0-p3 C57 ("48-gene NanoString panel on 600 patients"): the counts were read right, but COBRA's "more genes
than samples" lived only in its input check, so COBRA was offered in all four rounds. The rule is now one function
both call; every input_checks entry says whether a request can decide it, and a request one must map to a limit.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import pytest  # noqa: E402

from netzoo_agent_core.policy import ProjectPolicyError, ProjectPolicyLoader  # noqa: E402
from netzoo_agent_core.workflow_conditions import StatedSetting, conditions_for  # noqa: E402

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def policy():
    return ProjectPolicyLoader(ROOT).load()


@pytest.mark.parametrize("entry, ok", [
    ('  - text: "at least three total samples"\n    scope: request\n    limit: "min_samples"\n', True),
    ('  - "at least three total samples"\n', True),  # a plain string is scope file
    ('  - text: "at least three total samples"\n    scope: request\n', False),  # request without its limit
    ('  - text: "at least three total samples"\n    scope: file\n    limit: "min_samples"\n', False),
    ('  - text: "at least three total samples"\n    scope: request\n    limit: "whatever"\n', False),
])
def test_the_loader_holds_scope_and_limit(tmp_path, entry, ok):
    source = (ROOT / "workflows" / "bonobo.yaml").read_text()
    head = source.split("input_checks:\n")[0]
    path = tmp_path / "bonobo.yaml"
    path.write_text(head + "input_checks:\n" + entry)
    if ok:
        ProjectPolicyLoader._load_workflow_spec(path)
    else:
        with pytest.raises(ProjectPolicyError, match="scope request"):
            ProjectPolicyLoader._load_workflow_spec(path)


def test_an_enum_value_is_named_by_its_spelling_or_the_contracts_other_name_for_it():
    """p3-p4c C52: "saved as HDF5" named neither .h5 nor .hdf, so BONOBO was declined for its own default format."""
    from netzoo_agent_core.workflow_conditions import enum_value, setting_issue

    conditions = conditions_for("BONOBO")
    limit = conditions.settings["bonobo_output_format"]
    assert [enum_value(limit, words) for words in ("HDF5", ".hdf", "csv", "HDF5 or CSV")] == [".h5", ".hdf", ".csv", None]
    assert setting_issue(conditions, StatedSetting("BONOBO.bonobo_output_format", "saved as HDF5", "HDF5")) is None


def test_the_loader_holds_value_names_to_allowed_values(tmp_path):
    """Even where the registry and the YAML agree, another name must name an allowed value."""
    from dataclasses import replace

    from netzoo_agent_core.contracts import TaskDecision
    from netzoo_agent_core.policy import _control_from_spec, _validate_controls
    from workflow_registry import ACTION_DEFINITIONS

    source = (ROOT / "workflows" / "bonobo.yaml").read_text()
    assert "      HDF5: .h5\n" in source
    path = tmp_path / "bonobo.yaml"
    path.write_text(source.replace("      HDF5: .h5\n", "      HDF5: .hdf5\n"))
    spec = ProjectPolicyLoader._load_workflow_spec(path)
    definition = replace(ACTION_DEFINITIONS["run_bonobo"], controls=tuple(map(_control_from_spec, spec.controls)))
    with pytest.raises(ProjectPolicyError, match="value_names must name allowed enum values"):
        _validate_controls("run_bonobo", spec, definition, set(TaskDecision.model_fields))


