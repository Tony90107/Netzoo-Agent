"""2026-10-22 (user decision): group_membership and input_network say "not stated" apart from a stated value.

Held-out h5 Q26 ("split the tumors into somewhere between 2 and 5 subtypes") typed several_groups, the only grouping
value besides one_group, and SAMBAR was refused; input_network "none" was the only answer when a request said nothing
about a network, and code reads it as "the user has none" (R22-A)."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


_ASK = dict(scale="unstated", omics_layers=0, data_unit="not_stated", regulator_kinds=[], needs_sign=False,
            input_network="none", group_membership="not_about_groups", time_model="not_dynamic", spatial="not_spatial",
            samples_matched="not_stated", mutation_origin="not_stated", value_type="not_stated",
            mirna_driver="not_stated", _method={})


def _ask(**changes):
    return SimpleNamespace(**{**_ASK, **changes})


