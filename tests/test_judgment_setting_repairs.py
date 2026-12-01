"""Source-grounded regressions for H34, J17 and M25; no model calls or scientific runs."""
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from netzoo_agent_core.workflow_conditions import (
    boolean_value, conditions_for,
)


def reading(method, quote, *, settings=(), samples=None, samples_quote="", ask=""):
    return SimpleNamespace(named_method=method, named_method_quote=quote, quote=ask,
                           settings=[SimpleNamespace(name=n, quote=q, value_quote=v) for n, q, v in settings],
                           sample_count=samples, sample_count_quote=samples_quote, feature_counts=[])


@pytest.mark.parametrize("value", ["0.05", "0.5", "1.25", "confidence 0.05", "1e-3", "option1", "utf8"])
def test_decimal_fragments_are_never_boolean_tokens(value):
    assert boolean_value(value) is None


@pytest.mark.parametrize("value,quote,expected", [
    # "keep" alone settles nothing; the plain reader never reads a phrase it was not given (Claude split, 2026-10-21).
    ("keep", "keep the normalization by each patient's mutation burden", None),
    ("keep", "keep normalization off", None),
    ("keep false", "keep normalization false", False),
    ("keep true", "keep normalization true", True),
    ("keep the normalization by each patient's mutation burden.", "", None),
    ("keep normalization off.", "", False),
    ("maybe keep normalization", "", None),
    ("keep current settings", "", None),
    ("0", "", False), ("1", "", True), ("keep", "", None),
])
def test_keep_requires_context_and_preserves_negation(value, quote, expected):
    assert boolean_value(value, quote) is expected


def test_a_boolean_control_named_by_its_own_words_holds_without_a_phrase_list():
    """Claude split (2026-10-21): the control's own name, never a list of phrases, says the value words state it."""
    from netzoo_agent_core.workflow_conditions import control_boolean_value

    sambar = conditions_for("SAMBAR").settings
    assert control_boolean_value(sambar["norm_patient"], "keep the normalization by each patient's mutation burden")
    assert control_boolean_value(sambar["norm_patient"], "no normalization by patient burden") is False
    assert control_boolean_value(sambar["norm_patient"], "sparse-ish") is None
    assert control_boolean_value(sambar["cluster"], "") is None


