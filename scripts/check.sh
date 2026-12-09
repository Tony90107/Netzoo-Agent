#!/bin/sh
# The checks `make check` runs (architecture repair phase 8): switches, workflow specs, the lean rules document, then
# the full test suite. Run from the repository root, on the host or in the test image.
set -e
python -c "import sys; sys.path.insert(0, 'scripts'); from netzoo_agent_core.switches import check_environment; check_environment(); print('switches: OK')"
python scripts/workflow_specs.py --check
python scripts/lean_rules_doc.py --check && echo "lean rules document: OK"
# The deselected test needs sub-second process timing that Docker Desktop does not give reliably (publish_public.sh).
python -m pytest -q -p no:cacheprovider tests \
  --deselect tests/test_command_processes.py::CommandProcessTests::test_timeout_terminates_descendant_process "$@"
