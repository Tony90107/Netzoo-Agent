from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import json
import sys
from pathlib import Path


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import netzoo_agent_core.contracts as contracts  # noqa: E402


HISTORICAL_EXPORTS = [
    "EXECUTE_TOOLS",
    "TRACE_ENABLED",
    "VERBOSE_OUTPUT",
    "TRANSIENT_TRACE",
    "TOOL_TIMEOUT_SECONDS",
    "_TRANSIENT_TRACE_ACTIVE",
    "_TRANSIENT_TRACE_UPDATED_AT",
    "TRANSIENT_TRACE_MIN_SECONDS",
    "USER_VISIBLE_OUTPUT_LANGUAGE",
    "LIONESS_MODE_QUESTION",
    "PROJECT_ROOT",
    "SESSION_ROOT",
    "TOOL_LOG_ROOT",
    "TRACE_ROOT",
    "MEMORY_ROOT",
    "PROFILE_ROOT",
    "EPISODE_ROOT",
    "TOOL_RAW_MAX_CHARS",
    "DEFAULT_RETENTION_DAYS",
    "DEFAULT_SESSION_HARD_RETENTION_DAYS",
    "DEFAULT_ROUTER_MODEL",
    "DEFAULT_ROUTER_MAX_TOKENS",
    "DEFAULT_RESPONSE_MAX_TOKENS",
    "DEFAULT_TASK_TOKEN_BUDGET",
    "DEFAULT_LLM_TIMEOUT_SECONDS",
    "DEFAULT_LLM_MAX_RETRIES",
    "DEFAULT_TOOL_TIMEOUT_SECONDS",
    "MAX_RECOVERY_ATTEMPTS",
    "ROUTER_CONTEXT_MAX_CHARS",
    "DEFAULT_EPISODE_RETENTION_DAYS",
    "DEFAULT_EPISODE_DRY_RUN_RETENTION_DAYS",
    "DEFAULT_EPISODE_FAILED_RETENTION_DAYS",
    "DEFAULT_EPISODE_MAX_COUNT",
    "DEFAULT_EPISODE_MAX_BYTES",
    "_ui_text",
    "output_language_policy",
    "_clear_transient_trace",
    "_trace_line",
    "_trace",
    "AgentState",
    "AgentTurnInterrupted",
    "ClarificationInputError",
    "PreferenceProposal",
    "RouterDecision",
    "TaskDecision",
    "LLMUsage",
    "InputEvidence",
    "RequestedOutcome",
    "OutcomeEvidence",
    "OutcomeHypothesis",
    "SemanticDiscriminator",
    "EvidenceDimension",
    "CapabilityMatch",
    "CapabilityMatchStatus",
    "WorkflowStep",
    "WorkflowPlan",
    "EvaluationResult",
    "PlanRubricItem",
    "PlanEvaluationResult",
    "NextTurnPrompt",
    "CLI_FOLLOW_UP_STARTERS",
    "strip_cli_owned_follow_up_question",
    "ArtifactValidationResult",
    "ToolExecutionResult",
    "AgentsPolicyHeader",
    "WorkflowPolicySpec",
    "WorkflowOutputCapabilitySpec",
    "ProjectPolicySnapshot",
    "UserProfile",
    "Episode",
    "INPUT_ROLE_FIELDS",
    "OUTPUT_ROLE_FIELDS",
    "PARAMETER_FIELDS",
    "_display_path",
    "_is_demo_request",
]


def test_default_task_budget_covers_the_full_semantic_repair_route():
    # 2026-11-28: 30_000 -> 100_000 (a folder offer, its file-role read and the confirmation turn spent 30k; was .env only).
    assert contracts.DEFAULT_TASK_TOKEN_BUDGET == 100_000

# Updated deliberately on 2026-09-05: input_artifacts now names the closed
# artifact_type vocabulary and declares that its items are plain strings, after a
# live run recorded an object at input_artifacts[0]. Field meaning is unchanged.
# 2026-09-05: MatchBasis gained assumed_outcome, so a hypothesis kept advisory by
# its assumptions can be reported as registry guidance instead of a question.
# 2026-09-06: CapabilityMatch.hypothesis_actions maxItems 6 -> 12. That field is
# built by the matcher from the registry, never from model output, and a live run
# aborted because a wholly unresolved outcome ties across all twelve registered
# capabilities. Only that one bound changed. See Log 42.
# 2026-09-06: TaskDecision.hypothesis_actions maxItems 6 -> 12, the same
# registry-derived bound, now imported from one place. `assembly` copies
# CapabilityMatch.hypothesis_actions straight into this field, so widening only
# the producer left the abort intact one contract downstream and cost a second
# full-corpus round. Router output must not populate this field. See Log 53.
# 2026-09-06: community_assignment declares granularities={aggregate}, so its
# anyOf branch narrows from {aggregate, sample_specific, not_applicable, unknown}
# to {aggregate, unknown}. Only that one branch changed; no field was added,
# removed or renamed. See docs/research-log/sambar-agent-routing.md Log 31.
# 2026-09-08: OutcomeEvidence gained an anyOf pair -- an `explicit` entry must
# carry text_span, an `inferred` one need not. The rule existed only in prompt
# prose while the schema said the field was optional and defaulted to null, so
# the contract kept inviting the one shape `_grounded_span` was certain to
# reject: 185 of 188 entries in the largest issue family, 79% of them costing
# the whole interpretation. OutcomeHypothesis, TaskDecision and RouterDecision
# change only because they embed it; RequestedOutcome and CapabilityMatch are
# untouched, which is what confines the change to the evidence entry. See Log 92.
# 2026-09-08: MatchBasis gained unverified_evidence, the basis carried by a
# reading kept although one of its quotes could not be located in the request.
# It is the only basis that describes trust in the reading rather than fit to a
# capability, and invoke_router holds anything carrying it below exact and away
# from execution. Nothing else in these contracts changed. See Log 94.
# 2026-09-10: sample_cluster_assignment now declares its sole canonical
# operation=analyze in the artifact-dependent generation schema. This prevents
# a review patch from carrying the proposed network's infer operation into the
# terminal cohort-clustering result. Embedded schemas change transitively.
# 2026-09-10: tf_activity_matrix is now a first-class artifact so GIRAFFE's TFA
# output can be expressed without overloading optional selection tags. Those tags
# remain optional at both Python and provider boundaries. Contracts embedding
# ArtifactType or RequestedOutcome change transitively.
# The joint GRN/TFA result is now a first-class composite artifact whose support
# is derived from concrete produced-artifact components. This expands the same
# ArtifactType-bearing schemas without changing their transport shape.
# Signed partial regulatory-effect networks are now a first-class subtype, so
# the model can express coefficient direction without relying on optional tags.
# 2026-09-11: WorkflowPolicySpec records conditional required-input groups so
# guidance can state expression_file OR coexpression_file without making both
# sources mandatory.
# 2026-09-14: TaskDecision.matched_actions now uses ActionName rather than the
# narrower RecommendedAction because direct read-only tools (WEB-SEARCH and
# Context7) are valid exact matches but are not scientific workflow
# recommendations.
# 2026-09-22: refresh the six pins that transitively embed already-reviewed
# contract changes: the expanded RequestedOutcome selection-tag description and
# artifact/action vocabulary, WorkflowPlan handoff/recovery fields, and the
# registry-owned WorkflowPolicySpec input_validator. The direct contract tests
# for those fields remain the source of meaning; these hashes detect later drift.
# 2026-09-26: TaskDecision.discovered_inputs records files in a folder routing
# read that validated by content for an input role, reported to the user but
# never used (Log 188). Omitted from dumps while empty; the TaskDecision digest
# is the only schema change.
# 2026-09-30: STRING acquisition adds a direct action to ActionName and a typed
# network kind to TaskDecision. RouterDecision and CapabilityMatch embed ActionName.
# 2026-10-15 (M3): capability_check stores verified unknown-result scopes and numeric domains.
# Optional code-owned evidence only; older sessions default to empty maps.
# 2026-10-15 (core decision spec, phase 0): optional code-owned TaskDecision.core, the turn's four-way call,
# recorded in shadow; omitted from dumps while unset, so older sessions load unchanged.
# Phase 1: optional code-owned capability_check.goal / goal_quote (verified goal reading) and the CLARIFY need's
# inputs, question and goal quote; older sessions load unchanged.
# Phase 2: optional code-owned TaskDecision.fact_check (the fact agent's kept/rejected facts), the check's
# uncertain/stated quotes, FactQuestion's outcomes; WorkflowPolicySpec.input_checks (contract words for what the
# input check verifies) reaches ProjectPolicySnapshot. Older sessions and specs load unchanged.
# Phase 3: optional DeclinedPart.line (the DECLINE view renders from the call alone); older sessions load unchanged.
# Phase 4a: an input_checks entry may be an InputCheckSpec (text, scope, limit); plain strings still load as scope file.
# Phase 4b: optional code-owned CapabilityCheck.ruled_out (inputs the user says they do not have, verified words)
# and only_inputs / only_inputs_quote (the inputs the user says are all they have).
# 2026-10-16 (p4b/p4c both-wrong items): an enum control may give value_names (another name for an allowed value,
# "HDF5" -> ".h5"); specs without it load unchanged.
# Phase 5b (spec 13.3): optional code-owned CapabilityCheck.count_alternatives, CheckedRequirement.by_code and
# outcome_notes, FactQuestion.by_code and notes (a count given as candidates, each judged in code); older sessions load.
# Phase 5c (spec 13.4): optional code-owned FactCheck.open_results (a wanted result the user is unsure of with fewer
# than two options named: CLARIFY, never a fact); older sessions load unchanged.
SCHEMA_DIGESTS = {
    # 2026-11-08: SCORPION (run_scorpion, inspect_scorpion_inputs, its file roles and controls) and SPONGE
    # (build_priors and its settings) widen the action literals and add optional TaskDecision fields omitted while
    # unset; policy optional inputs allow 20.
    # 2026-09-27: optional advisory philosophy rationale, quotes, assumptions and capability gap;
    # existing condition recommendations remain valid. Execution fields unchanged.
    # 2026-09-29: optional quoted research hypotheses; no execution authority.
    # 2026-10-05: optional code-owned operation_authorization (requested and
    # forbidden operations read from the request); it can only refuse execution.
    # 2026-10-06 (Log 380): optional code-owned data_facts and applicability; advisory only.
    # 2026-10-06 (Log 383): optional code-owned data_plan (the turn's data-needs plan); reply only.
    # 2026-10-10 (Log 401): optional code-owned capability_check.provisional; reply only.
    # 2026-10-10 (Log 403): optional code-owned capability_check.gap_unconfirmed and each checked
    # requirement's asked_as (request or question); reply only.
    # 2026-10-12 (Log 412): optional code-owned capability_check.conditions (verified request conditions).
    # 2026-10-12 (Log 414): optional code-owned violations on each checked requirement; reply only.
    # 2026-10-14 (items 1-2): optional code-owned run_verdict; it can only refuse execution (the Plan Evaluator and
    # the executor gate require an approving one for an analysis run).
    # 2026-10-14 (item 5): optional code-owned file_checked on each checked requirement; reply only.
    # 2026-10-14 (M1): optional code-owned method, limits, instead and defaults on each checked requirement (the
    # ask's verified method, settings and data size, and what they rule out); they can only withhold a result.
    # 2026-10-20 (ROUND-07): the fact record's readers side_by_side / input_file, origin file, and conflict reasons
    # unsure_candidates / settled_by_file / file_disagrees (code-owned record; decisions unchanged on 979 readings).
    # 2026-10-20: count_reading_precedence records a duplicate numeric reading being set aside. Verified the schema
    # digest returns to the previous pin when only this FactConflict.reason enum value is removed.
    # 2026-10-21 (ROUND-20): code-owned claim_sentences on the check -- the sentences holding each registry-wide
    # claim's words; read by the reply only, so a registry-wide reason is said for a result in one of them.
    # 2026-10-21 (ROUND-21, R21-A): code-owned open_goal_quote on the check -- set only from a narrow goal read's quote
    # verified in the request, on a full gap no reason can be given for; it turns that DECLINE into CLARIFY.
    # 2026-10-23 (harness repair P1): code-owned FactQuestion.fact_key and FactCheck.queued (kept questions past
    # the two asked, still open). Verified the digest returns to the previous pin when only these two are removed.
    # 2026-10-27 (jev-overlap ROUND-2): code-owned CheckedRequirement.doubted_forms -- result forms Jev did not confirm,
    # whose form reason the reply leaves out; no model schema carries it. Reply only, calls unchanged.
    # 2026-11-04 (SNAIL normalization): ActionName gains normalize_expression (so RouterDecision and
    # CapabilityMatch change too); TaskDecision gains optional groups_file and snail_aggregation, omitted from
    # dumps while unset, so older sessions load and dump unchanged.
    # Same day: optional code-owned TaskDecision.then_action (the workflow a "normalize, then run X" request
    # names, planned on a later turn); omitted from dumps while unset.
    # Same day: optional code-owned TaskDecision.normalization_method (snail, or the R arms rle / tmm /
    # quantile); omitted from dumps while unset.
    # Same day: normalization_method gains fpkm, and optional TaskDecision.gene_lengths_file (FPKM's gene
    # lengths); omitted from dumps while unset.
    # Same day: optional code-owned TaskDecision.normalization_choice (named / need / default / answered, with the
    # verified need quotes and the candidate methods); omitted from dumps while unset.
    # Same day: PORCUPINE min/max_pathway_size are at least 4 (irlba's 3-component PCA needs 4 edges).
    # 2026-11-20 (lean decider): code-owned core.kind gains EXPLAIN and run_verdict.verdict gains contract_rules,
    # both written only by graph/lean_call.py (NETZOO_LEAN_DECIDER=on); every existing decision loads unchanged.
    # 2026-11-28 (request chain): optional code-owned later_actions, chain_settings and chain_step (the steps a request
    # carries after then_action, their settings, this step's place), omitted from dumps while unset. Second round: a
    # chain step may also be a preparation step (build_priors, normalize_expression: SNAIL -> SPONGE -> LIONESS-PANDA).
    # 2026-11-30 (PCA, t-SNE, UMAP on any table): optional code-owned table_file, reduction_method, observations,
    # n_components, perplexity and n_neighbors for reduce_dimensions; a chain step may be reduce_dimensions. All omitted
    # from dumps while unset, so every existing decision loads and dumps unchanged.
    "TaskDecision": "12ab59c699307ce5611915f068166571d36ffc671510293dfb641e2333e7750d",
    # 2026-11-30: the action names gain reduce_dimensions (PCA, t-SNE, UMAP).
    "RouterDecision": "7172d96953fbe9b6f2343d9e93fa5d7a78c5e077f7f8eb74b56be5554c1e7973",
    "RequestedOutcome": "9be3f9457d9e5346db5ab185b4afe128039ca973e9e54dfb31b2748a5e7f567e",
    "OutcomeEvidence": "0b014a1f66f97681cbd4359aa7c00a9e8ed1edaf762b53a9bb70fe40c4662e6f",
    "OutcomeHypothesis": "67a1a3d39863756ea1ef20d3534a86cc82b4d78dd12acd3ad1268c44c14a1bbc",
    "CapabilityMatch": "a34b0f5db554a5cd188b8f5aed543de119be4e0b2ce226cd2507943cd0a61049",
    # 2026-11-05: WorkflowPlan.raw_counts (raw-count note before a workflow reads the matrix).
    "WorkflowPlan": "8f4d999af958c4742d05eb1ae4cf7450fdeef366ad6b0336caaa02b4344eec95",
    "InputEvidence": "a02eac4efb7237a0a54188b6648f36300a35b555574554a2fccd0450bd804cda",
    "ToolExecutionResult": "5dc1715aafa8d1f284c7d7fb42ece1869317ea1af9ee7fd43cf5863360faebbc",
    "ProjectPolicySnapshot": "37eeddd90198d34b52903d119ac38b94400c5c5c13ab207a513586b11683616b",
    "UserProfile": "f1a5487412da7e287b7d64e0e37cc6e8d46af0940711af25294624e3f51bf72b",
    # Updated deliberately on 2026-09-10: episodes retain the typed scientific
    # outcome used for semantic memory retrieval.
    "Episode": "93fd3b12597043f940801781a4c91727ba349d209ccc197dbfc265b13ef27337",  # harness repair P4: input_revisions
}


def test_contracts_is_a_package_with_final_owners():
    assert hasattr(contracts, "__path__")
    for name in ("decisions", "outcomes", "planning", "results", "policy", "memory", "state"):
        importlib.import_module(f"netzoo_agent_core.contracts.{name}")


def test_contract_facade_exports_exact_historical_surface():
    assert contracts.__all__ == HISTORICAL_EXPORTS
    for name in HISTORICAL_EXPORTS:
        assert hasattr(contracts, name), name


def test_models_have_one_owner_and_preserve_identity():
    owners = {
        "decisions": ("PreferenceProposal", "RouterDecision", "TaskDecision"),
        "outcomes": (
            "RequestedOutcome",
            "OutcomeEvidence",
            "OutcomeHypothesis",
            "SemanticDiscriminator",
            "EvidenceDimension",
            "CapabilityMatch",
            "CapabilityMatchStatus",
        ),
        "planning": (
            "InputBundleOption",
            "InputEvidence",
            "WorkflowStep",
            "WorkflowPlan",
        ),
        "results": (
            "EvaluationResult",
            "PlanRubricItem",
            "PlanEvaluationResult",
            "ArtifactValidationResult",
            "ToolExecutionResult",
        ),
        "policy": (
            "AgentsPolicyHeader",
            "WorkflowPolicySpec",
            "WorkflowOutputCapabilitySpec",
            "ProjectPolicySnapshot",
        ),
        "memory": ("UserProfile", "Episode"),
        "state": (
            "AgentState",
            "AgentTurnInterrupted",
            "ClarificationInputError",
            "LLMUsage",
            "NextTurnPrompt",
        ),
    }
    for module_name, names in owners.items():
        owner = importlib.import_module(f"netzoo_agent_core.contracts.{module_name}")
        for name in names:
            assert getattr(contracts, name) is getattr(owner, name)


def test_contract_model_schemas_are_unchanged():
    for name, expected in SCHEMA_DIGESTS.items():
        payload = json.dumps(
            getattr(contracts, name).model_json_schema(),
            sort_keys=True,
            separators=(",", ":"),
        )
        assert hashlib.sha256(payload.encode()).hexdigest() == expected, name


def test_framework_and_presentation_names_have_single_owners():
    framework = importlib.import_module("netzoo_agent_core.framework_compat")
    presentation = importlib.import_module("netzoo_agent_core.presentation")
    settings = importlib.import_module("netzoo_agent_core.settings")
    assert contracts.AIMessage is framework.AIMessage
    assert contracts.tool is framework.tool
    assert contracts._trace is presentation._trace
    assert contracts._ui_text is presentation._ui_text
    assert contracts.PROJECT_ROOT is settings.PROJECT_ROOT


def test_contract_children_do_not_import_langgraph_directly():
    for module_name in ("decisions", "outcomes", "planning", "results", "policy", "memory", "state"):
        module = importlib.import_module(f"netzoo_agent_core.contracts.{module_name}")
        tree = ast.parse(inspect.getsource(module))
        imports = [
            node.module or ""
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
        ]
        assert not any(name.startswith("langgraph") for name in imports), module_name
