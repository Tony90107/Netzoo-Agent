# Known limitations and trade-offs

Last updated 2026-11-08. These are deliberate trade-offs or known gaps, not hidden behaviour.

## Trade-offs

- **Named producer workflows are trusted.** When a request says the input comes from a registered workflow
  (for example "the LIONESS-PANDA networks"), the agent types the file by that workflow's registered output
  (a regulatory network) and drops a conflicting data-type reading. If the user names the wrong producer, the
  conversation does not catch it; the file checks at run time are the remaining safeguard.
- **BONOBO no longer requires centered input.** netZooPy's BONOBO subtracts each gene's mean itself, so the
  agent no longer asks or refuses on centering. In the project's earlier internal evaluation sets, three items
  whose gold answer was "ask whether it is centered" are now "run BONOBO", and about ten more items drop centering
  from their gold reason. Scores reported before 2026-11-06 on those items are not comparable with current ones.
- **Named runs bypass a failed or empty interpretation.** "Run X ..." that names exactly one workflow (other
  named workflows only as input producers, not a question) goes to X's input flow even when the semantic reading
  failed or matched nothing.

- **SCORPION is only for single cells, and only single cells go to SCORPION.** The data unit is read by code from
  the request's own words (single-cell, scRNA-seq, snRNA-seq, 10x, single nuclei, or SCORPION named; pseudo-bulk
  counts as bulk). A single-cell request is matched against SCORPION and the network readers (CONDOR, PORCUPINE)
  only; any other request never sees SCORPION. A single-cell request that never says so is routed as bulk.
- **A missing motif prior is not routed through SPONGE automatically.** When the user says they have no motif
  prior, a workflow that needs one stays unavailable as asked, and the reason says SPONGE can build a human prior
  first; the user asks for it.

## Unverified assumptions

- RSEM-style expected counts are flagged as raw counts when at least half of the non-zero values are whole
  numbers. This threshold has not been checked on a real RSEM output file.
- SNAIL's group-preserving effect is small on raw counts (group weights near plain quantile); whether SNAIL should
  take raw counts or CPM, and whether it stays the default, are open questions.

## Data checks and their thresholds

Code reads these from the files; each is a heuristic, so a borderline file can be read either way.

- **Raw counts:** no negative value, a largest value of at least 100, and whole numbers (at least 99% of all values,
  or at least half of the non-zero values, as in RSEM expected counts). The sample totals are reported; when they are
  at least 1.5-fold apart the plan also says that depth differs. Before 2026-12-01 the 1.5-fold spread was required, so
  raw counts with similar sequencing depths were not recognised.
- **A single-cell table (only when looking for files):** at least half of the first 2,000 rows' values are zero, none
  is negative, some are above 1, and the columns are cells: at least 80% of the column names end in a cell barcode,
  or another table in the same folder lists at least half of them (cell metadata). A 10x Matrix Market folder always
  counts. Sparsity alone is not enough: a mutation table (97% zeros) once passed it.
- **Outputs of the six packages:** every value is a finite number, a network is not one constant value, and a PANDA
  network's TFs and genes appear in its inputs. SPONGE priors may be all ones.
- **Run records:** every successful step writes `<step>-<UTC time>.manifest.json` beside its outputs: the command,
  the step's settings, sha256 of each input and output file, the pinned upstream versions, the agent's commit and
  switch values, and the verdict the run was approved under. SPONGE uses JASPAR2026 unless the request names another
  release.

## Known gaps

- PUMA with a precomputed co-expression matrix: upstream netZooPy appears to recompute correlation from the
  expression file and ignore the matrix (read from source, not yet run).
- PORCUPINE: if dropping constant edges empties pathways, the error blames the gene namespace.
- Folder autofill asks when two files share a name.
- "Run PANDA then CONDOR" still asks "Did you mean CONDOR's result?".
- SPONGE builds human priors only, and needs internet access at run time. Without a TF list it downloads one
  genome-wide binding-site track for each of the 1,019 vertebrate JASPAR2026 CORE motifs, which takes hours.
- SCORPION's testEdges p-values come from an empirical null over all edges; with few networks per side (3 vs 3 on
  the toy data) they are very small and should be read with the effect sizes.
