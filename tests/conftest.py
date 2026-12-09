"""Optional release gate: skipped coverage is not passing coverage."""
import os

import pytest


@pytest.fixture(autouse=True)
def isolated_gene_authority(tmp_path_factory, monkeypatch):
    """Keep every test off the gene authority and out of the project cache.

    Online lookup is enabled by default in production because NCBI and Ensembl
    need no credentials. A test that wants the online path patches the resolver
    or overrides these variables itself.

    Every behaviour switch starts at its declared default, the value the app
    ships with (netzoo_agent_core.switches, 2026-11-30): a switch set in the
    shell or a .env never changes which decision path a test runs.
    """
    from netzoo_agent_core.switches import SWITCHES

    ablate = os.environ.get("NETZOO_TEST_ABLATE", "")  # phase 5: which tests hold each lean rule
    for name in SWITCHES:
        monkeypatch.delenv(name, raising=False)
    if ablate:
        monkeypatch.setenv("NETZOO_LEAN_RULES_OFF", ablate)
    monkeypatch.setenv("NETZOO_GENE_ONLINE_LOOKUP", "off")
    # Sidebar titles call the router model in a thread; tests never reach a provider.
    monkeypatch.setenv("NETZOO_AUTO_TITLE", "off")
    # Output tags written by a test run go to its own store, never the project's.
    monkeypatch.setenv("NETZOO_OUTPUT_TAGS_PATH", str(tmp_path_factory.mktemp("output-tags") / "output_tags.json"))
    monkeypatch.setenv(
        "NETZOO_GENE_CACHE_PATH",
        str(tmp_path_factory.mktemp("gene-cache") / "gene_validation.sqlite3"),
    )


@pytest.fixture(autouse=True)
def shipped_data_only(monkeypatch):
    """The project's data/ is searched as shipped: a user's own folder there (2026-11-24: data/porcupine-demo-ov,
    untracked) is the app's to find, not the tests'. Folders a test builds elsewhere are searched as usual."""
    import netzoo_agent_core.data.bundles as bundles
    from netzoo_agent_core.data.discovery import SHIPPED_DATA_DIRECTORIES
    from netzoo_agent_core.settings import PROJECT_ROOT

    data = (PROJECT_ROOT / "data").resolve()
    original = bundles._candidate_directories

    def shipped(action, nearby):
        kept = []
        for directory in original(action, nearby):
            try:
                parts = directory.relative_to(data).parts
            except ValueError:
                kept.append(directory)
                continue
            if not parts or parts[0] in SHIPPED_DATA_DIRECTORIES:
                kept.append(directory)
        return kept

    monkeypatch.setattr(bundles, "_candidate_directories", shipped)


def pytest_addoption(parser):
    parser.addoption(
        "--fail-on-skip", action="store_true", default=False,
        help="Fail the selected suite if any test or collection is skipped.",
    )


def pytest_configure(config):
    if config.getoption("--fail-on-skip"):
        config.pluginmanager.register(_SkipGate(), "netzoo-skip-gate")


class _SkipGate:
    def __init__(self):
        self.skipped = set()

    def pytest_collectreport(self, report):
        if report.skipped:
            self.skipped.add(report.nodeid)

    def pytest_runtest_logreport(self, report):
        if report.skipped:
            self.skipped.add(report.nodeid)

    def pytest_sessionfinish(self, session, exitstatus):
        if self.skipped and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter):
        if self.skipped:
            terminalreporter.write_sep("=", f"FAIL: --fail-on-skip detected {len(self.skipped)} skipped items")
