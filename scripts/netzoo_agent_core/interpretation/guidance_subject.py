"""Keep explanatory intent separate from the scientific subject being explained."""



SCIENTIFIC_GUIDANCE_INSTRUCTIONS = """
Scientific how/why/philosophy questions are guidance. Classify their scientific
subject, not the prose answer: binding-site (結合位點) predictions and motif priors,
even noisy or borrowed across species, concern regulatory_network, not covariance;
each patient's regulatory wiring is regulatory_network/sample_specific;
grouping a two-mode network is community_assignment/aggregate.
Preserve the subject without tool names or execution. Operation may be explain;
do not erase artifact_type. Probabilistic is a preference, not co-expression biology.
Keep supported inputs/roles/tags. Only no-subject definitions use unknown/not_applicable.
""".strip()


