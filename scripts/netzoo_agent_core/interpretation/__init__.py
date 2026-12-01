"""Deterministic task hydration, input discovery and the readings and replies that serve them."""

from . import (
    bonobo_demo,
    concept_answers,
    discovery,
    episode_reuse,
    extraction,
    hydration,
    provider_fallback,
)
from .discovery import (
    _best_named_file,
    _candidate_keywords,
    _choose_unambiguous_candidate,
    discover_demo_bundle,
    reusable_episode_inputs,
    _unlabeled_input_bindings,  # noqa: F401 -- internal compatibility facade
)
from .extraction import INPUT_LABELS, _mentions_unspecified_data_directory, _task_path, documentation_library_for_task, extract_preference_proposals
from .hydration import hydrate_router_decision
from .provider_fallback import _is_fatal_exception

_INTERPRETATION_IMPLEMENTATION_MODULES = (
    bonobo_demo,
    discovery,
    episode_reuse,
    extraction,
    hydration,
    provider_fallback,
    concept_answers,
)

__all__ = [
    "INPUT_LABELS",
    "_candidate_keywords",
    "_choose_unambiguous_candidate",
    "_task_path",
    "_mentions_unspecified_data_directory",
    "documentation_library_for_task",
    "extract_preference_proposals",
    "hydrate_router_decision",
    "_is_fatal_exception",
    "_best_named_file",
    "discover_demo_bundle",
    "reusable_episode_inputs",
]
