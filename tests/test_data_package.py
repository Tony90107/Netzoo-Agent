from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import netzoo_agent_core.execution as execution  # noqa: E402


def test_data_is_a_package_with_final_owners():
    data = importlib.import_module("netzoo_agent_core.data")
    assert hasattr(data, "__path__")
    for name in ("discovery", "paths", "tables", "inspection", "bundles", "transforms", "artifacts"):
        importlib.import_module(f"netzoo_agent_core.data.{name}")


def test_the_compatibility_facades_are_gone():
    # Phase 8 (2026-12-01): modules that only re-exported another module's names were removed; the owners stay.
    for name in ("artifact_validation", "bundles", "path_safety", "preparation", "validation", "interaction",
                 "data.table_validation", "data.preparation"):
        assert importlib.util.find_spec(f"netzoo_agent_core.{name}") is None, name


def test_executor_reexports_moved_inspection_names():
    inspection = importlib.import_module("netzoo_agent_core.data.inspection")
    assert execution._expression_sample_count is inspection.expression_sample_count
    assert (
        execution._inspect_condor_inputs_impl
        is inspection.inspect_condor_inputs_impl
    )


def test_data_has_pure_owners_and_external_tool_adapters():
    tables = importlib.import_module("netzoo_agent_core.data.tables")
    transforms = importlib.import_module("netzoo_agent_core.data.transforms")
    importlib.import_module("netzoo_agent_core.data.discovery")
    adapters = importlib.import_module("netzoo_agent_core.tool_adapters")

    assert hasattr(adapters.inspect_netzoo_inputs, "invoke") and hasattr(adapters.format_expression_for_netzoo, "invoke")
    assert not hasattr(tables.inspect_netzoo_inputs_report, "invoke")
    assert not hasattr(transforms.format_expression_for_netzoo_impl, "invoke")


def test_pure_data_owners_have_no_upward_or_framework_imports():
    forbidden = {
        "cli",
        "evaluation",
        "execution",
        "framework_compat",
        "graph",
        "interpretation",
        "planning",
        "routing",
        "tool_adapters",
    }
    for module_name in (
        "discovery",
        "tables",
        "transforms",
        "inspection",
        "bundles",
        "paths",
        "artifacts",
    ):
        module = importlib.import_module(f"netzoo_agent_core.data.{module_name}")
        tree = ast.parse(inspect.getsource(module))
        dependencies = {
            (node.module or "").split(".", 1)[0]
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.level >= 1
        }
        assert dependencies.isdisjoint(forbidden), (
            module_name,
            dependencies & forbidden,
        )


def test_data_modules_do_not_depend_on_orchestration_or_executor():
    forbidden = {
        "cli",
        "evaluation",
        "execution",
        "graph",
        "interpretation",
        "planning",
        "routing",
    }
    for module_name in (
        "discovery",
        "paths",
        "tables",
        "inspection",
        "bundles",
        "transforms",
        "artifacts",
    ):
        module = importlib.import_module(f"netzoo_agent_core.data.{module_name}")
        tree = ast.parse(inspect.getsource(module))
        relative_imports = {
            (node.module or "").split(".", 1)[0]
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.level >= 1
        }
        assert relative_imports.isdisjoint(forbidden), module_name
