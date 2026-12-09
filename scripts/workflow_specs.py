#!/usr/bin/env python3
"""Check the workflow specs against the Python registry, which is their source (architecture repair phase 8).

- workflows/*.yaml: the run workflows, loaded and checked field by field by the policy loader (ProjectPolicyLoader).
- workflows/preparation/*.yaml: SPONGE, SNAIL and dimension reduction, which the run allow-list does not hold; their
  action, workflow, required and optional inputs and defaults must equal workflow_registry.ACTION_DEFINITIONS.

usage: python3 scripts/workflow_specs.py --check   (exit 1 and the differences when a spec disagrees)
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from netzoo_agent_core.policy import ProjectPolicyLoader  # noqa: E402
from workflow_registry import ACTION_DEFINITIONS  # noqa: E402

PREPARATION_ACTIONS = ("build_priors", "normalize_expression", "reduce_dimensions")


def preparation_problems() -> list[str]:
    problems, seen = [], set()
    for path in sorted((ROOT / "workflows" / "preparation").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        action = spec.get("action")
        definition = ACTION_DEFINITIONS.get(action)
        if spec.get("kind") != "preparation" or definition is None:
            problems.append(f"{path.name}: not a preparation spec of a registered action ({action})")
            continue
        seen.add(action)
        expected = {"workflow": definition.workflow, "required_inputs": list(definition.required_inputs),
                    "optional_inputs": list(definition.optional_inputs),
                    "defaults": dict(definition.executor_defaults)}
        for key, value in expected.items():
            if spec.get(key) != value:
                problems.append(f"{path.name}: {key} is {spec.get(key)!r}, the registry says {value!r}")
        for key in ("description", "conventions", "input_checks"):
            if not spec.get(key):
                problems.append(f"{path.name}: {key} is missing")
    problems += [f"no preparation spec for {action}" for action in PREPARATION_ACTIONS if action not in seen]
    return problems


def main() -> int:
    problems = []
    try:
        ProjectPolicyLoader(ROOT).load()  # the run workflows: fails closed on any difference from the registry
    except Exception as error:  # noqa: BLE001 - reported, then exit 1
        problems.append(f"workflows/*.yaml: {error}")
    problems += preparation_problems()
    for problem in problems:
        print(problem)
    if "--check" in sys.argv:
        print("workflow specs: " + ("OK" if not problems else f"{len(problems)} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
