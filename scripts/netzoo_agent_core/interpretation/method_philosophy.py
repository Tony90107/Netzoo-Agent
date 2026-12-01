"""Scientific meaning of registry method tags, shared by advice and rendering.

These explain capabilities; they never select a method from request keywords.
Sources: https://netzoo.github.io/zooanimals/ss/ and
https://netzoo.github.io/netZooR/articles/CONDOR.html
https://netzoo.github.io/zooanimals/cobra/
https://netzoo.github.io/zooanimals/dragon/
https://netzoo.github.io/zooanimals/sambar/
https://github.com/kuijjerlab/PORCUPINE (Belova et al. 2023)
https://github.com/kuijjerlab/SCORPION (Osorio, Capasso & Kuijjer 2024)
https://netzoo.github.io/zooanimals/panda/panda/
https://netzoo.github.io/zooanimals/panda/puma/ and netZooPy puma/calculations.py
https://netzoo.github.io/netZooR/articles/TutorialOTTER.html
"""

_PHILOSOPHIES = {
    "covariate_association": (
        "COBRA models co-expression as a function of sample covariates through "
        "conditional covariance estimation. Correcting gene means alone may leave "
        "covariance confounding. Covariate-associated components are not TF-to-gene "
        "regulatory edges or proof that a covariate causes the expression pattern."
    ),
    "partial_correlation": (
        "DRAGON fits a two-layer Gaussian graphical model with layer-aware shrinkage. "
        "Partial correlations describe associations conditional on the other measured "
        "features under that model; they are not directed causal effects. The two "
        "omics layers must refer to matched samples."
    ),
    "biologically_informed_matrix_factorization": (
        "GIRAFFE jointly factors expression into a regulatory-effect matrix and "
        "sample-varying TF activities using biological priors. Signed effects describe "
        "the fitted activation/repression relationship, while activity differs from "
        "the TF's own expression. These fitted coefficients do not alone establish causality."
    ),
    "somatic_mutation": (
        "SAMBAR reduces sparse mutation data to pathway-level scores with gene-length "
        "and, when configured, patient mutation-burden normalization. Patient distances "
        "and subtype labels depend on the downstream clustering settings; they are "
        "distinct from gene communities in a regulatory network."
        " This is pathway aggregation followed by distance-based clustering, not "
        "non-negative matrix factorization; a mutation score does not establish "
        "permanent functional loss or equivalence of every mutation in a pathway."
    ),
    "single_cell": (
        "SCORPION counters single-cell sparsity by coarse-graining: it builds a k-nearest-neighbour graph of "
        "cells on principal components, merges similar cells into super-cells (about gamma cells each) and "
        "averages their expression, then runs PANDA's message passing with the motif and PPI priors on the "
        "super-cells. Built per group of cells with the same priors, the networks are comparable, and "
        "testEdges compares them with a moderated t-test. It does not give one network per individual cell."
    ),
    "pathway_heterogeneity": (
        "PORCUPINE takes the edges that target each pathway's genes in every sample's "
        "LIONESS network, scales each edge across samples and runs a PCA; the share of "
        "variance on PC1 measures how coherently that pathway's regulation varies between "
        "samples. PC1 variance is compared with size-matched random gene sets by a "
        "one-tailed t-test and Cohen's d, then FDR-adjusted. It finds heterogeneity "
        "without predefined groups; it is not a group comparison, does not build the "
        "networks, and a heterogeneous pathway is not proof of a causal driver."
    ),
    "leave_one_out_network_inference": (
        "LIONESS represents the cohort network through sample contributions: "
        "W_q = N*W_all - (N-1)*W_without_q, where N is the cohort size and the "
        "same base estimator is fitted with and without sample q. The leave-one-out "
        "network alone is not the patient's network. This borrows cohort information; "
        "it does not estimate a correlation from one isolated observation or prove causality."
        " With PANDA, edge weights are inferred regulatory support, not measured "
        "binding strength. Cross-sectional networks do not establish temporal rewiring."
    ),
    "bipartite_community_detection": (
        "CONDOR uses bipartite modularity and BRIM: regulator and target nodes remain "
        "separate partitions, and between-partition connectivity is compared with a "
        "degree/strength-preserving bipartite null model. A giant community can reflect "
        "an unsuitable null model, resolution or weight handling. Hubs alone do not "
        "prove every conventional algorithm fails, and bipartite modularity does not "
        "guarantee biologically meaningful modules. Verify the edge-weight conventions."
    ),
    "bayesian": (
        "BONOBO applies Bayesian estimation and shrinkage to sample-specific gene-gene "
        "co-expression. It does not model uncertain TF-binding/motif priors or return "
        "TF-to-gene regulatory edges. A shared probabilistic philosophy does not make "
        "these scientific outputs interchangeable."
    ),
    # netZooPy puma/calculations.py: miRNA rows/columns of the cooperativity
    # matrix are reset to their initial values after every update
    # (ppi_matrix[s1] = TFCoopInit[s1]); co-expression is Pearson correlation
    # of target genes compared by continuous Tanimoto similarity (Log 261).
    "mirna_regulation": (
        "PUMA extends PANDA's message passing to miRNA regulators. Their prior "
        "edges usually come from sequence-based target prediction such as "
        "TargetScan or miRanda, and can sit in the same prior as TF motif edges. "
        "Because miRNAs do not form the protein complexes that the cooperativity "
        "network represents, PUMA keeps each miRNA's cooperativity with other "
        "regulators at its initial value instead of updating it. Evidence for a "
        "miRNA-gene edge therefore comes from agreement between the predicted "
        "targets and target-gene co-expression; the miRNA's own expression is not "
        "used, and anti-correlation receives no special weight for repression."
    ),
    "message_passing": (
        "Message passing iteratively reconciles a regulator-target prior with other "
        "biological evidence networks. Other evidence can revise the initial edge "
        "support, but the resulting weights are integrated network scores, not "
        "calibrated posterior probabilities of prior reliability."
    ),
    "relaxed_graph_matching": (
        "OTTER optimizes a TF-gene matrix W so that W W-transpose matches the TF-TF "
        "interaction network and W-transpose W matches gene co-expression. Its lambda "
        "balances those two fit terms and gamma regularizes W; a PPI-transformed "
        "motif matrix initializes W rather than contributing a motif-fidelity "
        "term to that loss. "
        "Neither parameter estimates motif-prior reliability, and "
        "optimized edge scores are not posterior probabilities."
    ),
}


def method_philosophies_for(selection_tags) -> tuple[str, ...]:
    return tuple(text for tag, text in _PHILOSOPHIES.items() if tag in selection_tags)


