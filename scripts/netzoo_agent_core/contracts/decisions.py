"""Routing and capability decision contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from workflow_registry import ActionName, IntentType, PreferenceKey, RecommendedAction

ChainAction = RecommendedAction | Literal["build_priors", "normalize_expression", "reduce_dimensions"]
"""A step of a multi-step request: a workflow, or a preparation step planned by the lean call (2026-11-28)."""

from .authorization import OperationAuthorization
from .run_verdict import RunVerdict
from .core_decision import CoreDecision
from .normalization import NormalizationChoice, log_transform_value
from .outcomes import (
    RUNNABLE_CAPABILITY_COUNT,
    AddressedConcern,
    AdvisoryRecommendation,
    MethodCapabilityGap,
    CapabilityMatchStatus,
    MatchBasis,
    OutcomeHypothesis,
    RejectedMethod,
    RequestedOutcome,
)

class PreferenceProposal(BaseModel):
    key: PreferenceKey
    value: str
    reason: str


class IntentDecision(BaseModel):
    """LLM-owned answer/execute choice with no workflow-selection authority."""

    mode: Literal["answer", "execute"]
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=300)


class RouterDecision(BaseModel):
    """LLM-owned semantic routing proposal, bounded by the action allowlist."""

    action: ActionName
    selected_action: ActionName | None = Field(
        default=None,
        description="Selected action; action remains as the migration-compatible alias.",
    )
    candidate_actions: list[ActionName] = Field(default_factory=list, max_length=6)
    in_scope: bool = True
    intent_type: IntentType = "unknown"
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=600)
    semantic_goal: str | None = Field(default=None, max_length=240)
    clarification_question: str | None = Field(default=None, max_length=300)
    outcome_hypotheses: list[OutcomeHypothesis] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Bounded interpretations of the scientific result. Preserve competing "
            "interpretations instead of erasing known evidence. An empty list "
            "triggers one workflow-independent semantic interpretation call."
        )
    )

    @property
    def requested_outcome(self) -> RequestedOutcome | None:
        """Compatibility view until all consumers read outcome hypotheses directly."""
        if len(self.outcome_hypotheses) != 1:
            return None
        return self.outcome_hypotheses[0].outcome

class TaskDecision(BaseModel):
    """A capability-aware routing decision for the allow-listed NetZoo agent."""

    action: ActionName
    in_scope: bool = Field(
        description="True only when the requested operation is supported by this agent."
    )
    should_execute: bool = Field(
        description="True only when a tool call is necessary to fulfil the request now."
    )
    intent_type: IntentType = Field(
        default="unknown",
        description=(
            "High-level user intent. answer_question means explain concepts, "
            "formats, inputs, or usage without running local tools."
        ),
    )
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    candidate_actions: list[ActionName] = Field(default_factory=list, max_length=6)
    recommended_actions: list[RecommendedAction] = Field(
        default_factory=list,
        description=(
            "Code-owned exact match or fallback candidate sequence, distinguished by "
            "capability_match_status. Router output must not populate this field."
        ),
    )
    requested_outcome: RequestedOutcome | None = None
    outcome_hypotheses: list[OutcomeHypothesis] = Field(
        default_factory=list, max_length=3
    )
    capability_match_status: CapabilityMatchStatus | None = None
    match_basis: MatchBasis = "semantic"
    rejected_methods: list[RejectedMethod] = Field(default_factory=list)
    # Exact matches can be either a runnable scientific capability or a direct
    # retrieval action such as ``web_search``/``query_context7``.  Keep this
    # field aligned with the registry's ActionName contract; the narrower
    # RecommendedAction type is reserved for workflow recommendations and
    # compositions.
    matched_actions: list[ActionName] = Field(default_factory=list)
    # Same bound as CapabilityMatch, from the same registry-derived source.
    # `assembly` copies the match straight into this field, so a cap of its own
    # only decides how many candidates it takes to abort the run.
    hypothesis_actions: list[RecommendedAction] = Field(
        default_factory=list, max_length=RUNNABLE_CAPABILITY_COUNT
    )
    alternative_actions: list[RecommendedAction] = Field(default_factory=list)
    mismatch_dimensions: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    # Advisory only (Log 139): a preferred candidate among tied workflows,
    # backed by quoted experimental conditions. It never changes action,
    # should_execute, capability_match_status or matched_actions.
    # Omitted from dumps while unset, so every existing serialized decision is
    # byte-identical to before this field existed.
    advisory_recommendation: AdvisoryRecommendation | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    advisory_capability_gap: MethodCapabilityGap | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    # Practical concerns the request states, quoted and grounded, that the
    # guidance reply answers from the registry (Log 223). Advisory like the
    # recommendation above; omitted from dumps while empty.
    addressed_concerns: list[AddressedConcern] = Field(
        default_factory=list, max_length=6, exclude_if=lambda value: not value,
    )
    # Folders whose file contents routing read to advise among tied
    # workflows (Log 154); lets every reply say so truthfully. Omitted from
    # dumps while empty.
    inspected_directories: list[str] = Field(
        default_factory=list, exclude_if=lambda value: not value,
    )
    # Files in those folders that validated by content for an input role,
    # as `role=path`, reported without being used (Log 188). Omitted from
    # dumps while empty.
    discovered_inputs: list[str] = Field(
        default_factory=list, exclude_if=lambda value: not value,
    )
    # Operation authority read from the request's own words, kept apart from
    # the capability match above (diagnostics F1/F2): which operations it asks
    # for now, which it forbids, and any execution that refused. Code-owned;
    # omitted from dumps while unset.
    operation_authorization: OperationAuthorization | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    # Verdict layer step 1: both model readings (intent router, semantic interpreter) asked for the work to be done
    # now, so a single workflow the final verdict credits is run (r17: 75/90 run commands were answered as guidance).
    # Code-owned; omitted while False.
    execution_requested: bool = Field(default=False, exclude_if=lambda value: not value)
    # Verdict layer items 1-2 (2026-10-14): the capability verdict a run is planned under, bound to its workflow
    # and request; the Plan Evaluator and the executor gate refuse a run it does not approve. Code-owned;
    # omitted while unset.
    run_verdict: RunVerdict | None = Field(default=None, exclude_if=lambda value: value is None)
    # Core decision spec (2026-10-15): the turn's four-way call (`interpretation.core_decision.decide_core`).
    # Phase 0 records it in shadow; nothing reads it. Code-owned; omitted while unset.
    core: CoreDecision | None = Field(default=None, exclude_if=lambda value: value is None)
    missing_inputs: list[str] = Field(default_factory=list)
    expression_file: str | None = None
    design_file: str | None = None
    # SNAIL normalization (normalize_expression): sample-to-group TSV and how tied values
    # are aggregated. Omitted from dumps while unset, so existing decisions dump unchanged.
    groups_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    gene_lengths_file: str | None = Field(default=None, exclude_if=lambda value: value is None)  # FPKM's gene lengths
    # ComBat-seq before the normalization (2026-12-06): the sample-to-batch file, and whether the request asks for batch
    # correction (so a missing batch file is asked for). Omitted while unset.
    batch_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    batch_correction: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    # 2026-12-10: the sample-sheet columns holding the batch and the condition, when the batch or groups file is a
    # sheet; and "none" once the user chose to correct with no condition kept (the groups question is then not asked).
    batch_column: str | None = Field(default=None, exclude_if=lambda value: value is None)
    group_column: str | None = Field(default=None, exclude_if=lambda value: value is None)
    batch_condition: Literal["none"] | None = Field(default=None, exclude_if=lambda value: value is None)
    snail_aggregation: Literal["median", "mean", "auto"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    # The workflow a "normalize, then run X" request names: planned on the next turn with the normalized matrix as
    # its expression input, after the normalization has run. Code-owned; omitted from dumps while unset.
    # 2026-11-28: a preparation step may come next too (SNAIL -> SPONGE -> LIONESS-PANDA).
    then_action: ChainAction | None = Field(default=None, exclude_if=lambda value: value is None)
    # 2026-11-28: the request's steps after then_action ("normalize, build LIONESS networks, then run PORCUPINE"), each
    # offered in turn once the one before it has run, and the settings the request gave those later steps
    # ("PORCUPINE.max_pathway_size": "200"), applied when their step is planned. Code-owned; omitted while unset.
    later_actions: list[ChainAction] = Field(default_factory=list, max_length=6, exclude_if=lambda value: not value)
    chain_settings: dict[str, str] = Field(default_factory=dict, max_length=40, exclude_if=lambda value: not value)
    # This step's place in the request's steps (1 = the first); with then_action and later_actions the plan panel
    # shows "Step 2 of 3". Code-owned; omitted while unset.
    chain_step: int | None = Field(default=None, ge=1, le=12, exclude_if=lambda value: value is None)
    # normalize_expression's method: SNAIL (PySNAIL, the default) or a comparison arm run in R. Omitted while unset.
    normalization_method: Literal["snail", "rle", "tmm", "quantile", "fpkm"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    # 2026-12-06 (user): log2(x+1) (log2p1, what a plain "log(x+1)" means) or the natural log(x+1) (log1p) of the
    # normalized values, after any of the five methods. Omitted while unset (no log transform).
    log_transform: Literal["log1p", "log2p1"] | None = Field(default=None, exclude_if=lambda value: value is None)
    # Why it is set: the request asked for it, or its next step takes it on its own (PCA/t-SNE/UMAP, PANDA).
    # Code-owned; omitted while unset.
    # "declined": the request said no log (or a base not offered); the record keeps it, so a later PANDA plan on the
    # matrix does not suggest the log again.
    log_choice: Literal["asked", "auto", "declined"] | None = Field(default=None, exclude_if=lambda value: value is None)

    @field_validator("log_transform", mode="before")
    @classmethod
    def _log_transform_words(cls, value):
        """A setting read as words ("log(x+1)", "log2(x+1)", "yes", "none") as the field takes it."""
        if value is True:
            return "log2p1"
        if value in (False, None, ""):
            return None
        if not isinstance(value, str):
            return value
        return log_transform_value(value)

    # How that method was chosen (named, read from the request's stated needs, or the default); with several
    # candidates the method stays unset and is asked. Code-owned; omitted while unset.
    normalization_choice: NormalizationChoice | None = Field(default=None, exclude_if=lambda value: value is None)
    # PCA, t-SNE or UMAP on any numeric table (reduce_dimensions, 2026-11-30): the table, the method, which axis
    # holds the points and the method's settings, read from the request's words. Omitted from dumps while unset.
    table_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    reduction_method: Literal["pca", "tsne", "umap"] | None = Field(default=None, exclude_if=lambda value: value is None)
    observations: Literal["auto", "columns", "rows"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    n_components: int | None = Field(default=None, ge=1, le=50, exclude_if=lambda value: value is None)
    perplexity: float | None = Field(default=None, gt=0, exclude_if=lambda value: value is None)
    n_neighbors: int | None = Field(default=None, ge=2, exclude_if=lambda value: value is None)
    # Colour the points by metadata columns (2026-12-06): the table, the columns ("stage,age") and their type ("auto",
    # "discrete", "continuous" or "stage=discrete,age=continuous"). Omitted while unset.
    metadata_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    color_by: str | None = Field(default=None, exclude_if=lambda value: value is None)
    color_type: str | None = Field(default=None, exclude_if=lambda value: value is None)
    motif_file: str | None = None
    ppi_file: str | None = None
    mirna_file: str | None = None
    coexpression_file: str | None = None
    taxon: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description=(
            "Requested organism or taxon for gene validation, such as "
            "Homo sapiens or Mus musculus; leave unset when the user did not specify one."
        ),
    )
    string_network_type: Literal["functional", "physical", "regulatory"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    output_file: str | None = None
    lioness_output: str | None = None
    network_file: str | None = None
    mutation_file: str | None = None
    exon_size_file: str | None = None
    cancer_gene_file: str | None = None
    pathway_file: str | None = None
    # PORCUPINE: a labelled edges-by-samples network (LIONESS text output) and its controls.
    # Omitted from dumps while unset, so existing decisions dump unchanged; executor_defaults fill them.
    sample_network_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    min_pathway_size: int | None = Field(default=None, ge=4, exclude_if=lambda value: value is None)
    max_pathway_size: int | None = Field(default=None, ge=4, exclude_if=lambda value: value is None)
    n_permutations: int | None = Field(default=None, ge=2, exclude_if=lambda value: value is None)
    n_cores: int | None = Field(default=None, ge=1, exclude_if=lambda value: value is None)
    scale_data: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    fdr_threshold: float | None = Field(default=None, gt=0.0, le=1.0, exclude_if=lambda value: value is None)
    min_effect_size: float | None = Field(default=None, ge=0.0, exclude_if=lambda value: value is None)
    seed: int | None = Field(default=None, exclude_if=lambda value: value is None)
    # SCORPION (2026-11-08): single-cell genes x cells counts (a table or a 10x directory), a cell metadata table and
    # the networks to build and compare. Omitted from dumps while unset; executor_defaults fill them.
    cell_expression_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    cell_metadata_file: str | None = Field(default=None, exclude_if=lambda value: value is None)
    group_by: list[str] | None = Field(default=None, max_length=4, exclude_if=lambda value: value is None)
    compare_by: str | None = Field(default=None, min_length=1, max_length=120, exclude_if=lambda value: value is None)
    group1: str | None = Field(default=None, min_length=1, max_length=200, exclude_if=lambda value: value is None)
    group2: str | None = Field(default=None, min_length=1, max_length=200, exclude_if=lambda value: value is None)
    paired: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    normalize_data: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    gamma_value: float | None = Field(default=None, ge=1.0, exclude_if=lambda value: value is None)
    n_pc: int | None = Field(default=None, ge=2, exclude_if=lambda value: value is None)
    assoc_method: Literal["pearson", "spearman", "pcNet"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    alpha_value: float | None = Field(default=None, ge=0.0, le=1.0, exclude_if=lambda value: value is None)
    min_cells: int | None = Field(default=None, ge=1, exclude_if=lambda value: value is None)
    z_scaling: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    # SPONGE priors (build_priors, 2026-11-08): read from the request's own words; unset values take SPONGE's defaults.
    sponge_tf_names: list[str] | None = Field(default=None, max_length=400, exclude_if=lambda value: value is None)
    jaspar_release: str | None = Field(default=None, pattern=r"^JASPAR20\d\d$", exclude_if=lambda value: value is None)
    genome_assembly: Literal["hg38", "hg19", "hs1"] | None = Field(default=None, exclude_if=lambda value: value is None)
    # dev-bank-2026-11-19: what the request's words say that stops a SPONGE run (two or an unsupported genome assembly,
    # no internet access), each a sentence for the preflight to report; code-read, never the model's.
    sponge_blockers: list[str] | None = Field(default=None, max_length=8, exclude_if=lambda value: value is None)
    promoter_upstream: int | None = Field(default=None, ge=0, le=100_000, exclude_if=lambda value: value is None)
    promoter_downstream: int | None = Field(default=None, ge=0, le=100_000, exclude_if=lambda value: value is None)
    motif_score_threshold: int | None = Field(default=None, ge=0, le=1000, exclude_if=lambda value: value is None)
    ppi_score_threshold: int | None = Field(default=None, ge=0, le=1000, exclude_if=lambda value: value is None)
    omics_layer_1: str | None = None
    omics_layer_2: str | None = None
    output_dir: str | None = None
    prefix: str | None = None
    norm_patient: bool = True
    kmin: int = Field(default=2, ge=2)
    kmax: int = Field(default=4, ge=2)
    gmt_msigdb: bool = True
    subset_cancer_genes: bool = True
    distance: str = Field(default="binomial", min_length=1, max_length=80)
    linkage: str = Field(default="complete", min_length=1, max_length=80)
    cluster: bool = True
    with_header: bool = False
    # BONOBO's API-specific output and sample-selection controls are kept
    # separate from the shared DRAGON/OTTER output_format field.
    bonobo_output_format: Literal[".h5", ".hdf", ".txt", ".csv"] = ".h5"
    sample_names: list[str] = Field(default_factory=list)
    sparsify: bool = False
    bonobo_confidence: float = Field(default=0.05, gt=0.0, lt=1.0)
    save_pvals: bool = False
    keep_in_memory: bool = False
    delta: float | None = Field(default=None, gt=0.0, le=1.0)
    log_transformed: bool | None = None
    centered: bool | None = None
    genes_axis: Literal["auto", "rows", "columns"] = "auto"
    output_format: Literal["matrix", "edge_list"] = "matrix"
    computing: Literal["cpu", "gpu"] = "cpu"
    precision: Literal["single", "double"] = "double"
    lam: float = Field(default=0.035, ge=0.0, le=1.0)
    gamma: float = Field(default=0.335, ge=0.0)
    iterations: int = Field(default=60, ge=1)
    eta: float = Field(default=0.00001, gt=0.0)
    bexp: float = Field(default=1.0, gt=0.0)
    lambda1: float | None = Field(default=None, ge=0.0, le=1.0)
    lambda2: float | None = Field(default=None, ge=0.0, le=1.0)
    library_name: str | None = None
    library_id: str | None = None
    docs_query: str | None = None
    web_query: str | None = None

__all__ = ['IntentDecision', 'PreferenceProposal', 'RouterDecision', 'TaskDecision']
