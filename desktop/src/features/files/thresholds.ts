/**
 * Significance thresholds on a pathway or term table.
 *
 * A result that lists pathways (or GO / KEGG / Reactome terms) with p-values
 * only means something once a cut-off is chosen, and how many terms survive
 * depends on that choice. This module reads such a table and answers, for any
 * pair of thresholds, which rows pass and how the count moves as either one
 * moves.
 *
 * PORCUPINE's pathway table is read first-class: its own rule is
 * `padj < fdr_threshold & effect_size > min_effect_size`, and the run's values
 * of both are in the manifest written beside it. Any other table with a term
 * column and a p-value column (for example an enrichment table someone copied
 * into outputs/) is read with the common column names of clusterProfiler,
 * g:Profiler, Enrichr and GSEA.
 */

export type ThresholdTable = {
  kind: "porcupine" | "enrichment";
  termColumn: string;
  /** The column the significance threshold applies to. */
  pColumn: string;
  /** False when the table has only raw p-values. */
  adjusted: boolean;
  effectColumn: string | null;
  /** NES can be negative: its size counts, not its sign. */
  effectAbsolute: boolean;
  countColumn: string | null;
  /** The run's own verdict, when the table carries one (PORCUPINE's `significant`). */
  verdictColumn: string | null;
  rows: ThresholdRow[];
  /** Rows dropped because their p-value is not a number. */
  unreadable: number;
};

export type ThresholdRow = {
  term: string;
  p: number;
  effect: number | null;
  /** Effect with a sign: PORCUPINE stores |d|, so below-null pathways get theirs back from the PC1 columns. */
  signedEffect: number | null;
  count: number | null;
  verdict: boolean | null;
};

export type Thresholds = { fdr: number; minEffect: number; minCount: number };

const norm = (name: string) => name.trim().toLowerCase().replace(/[\s_.-]+/g, "");

function find(columns: string[], names: string[]): number {
  const wanted = names.map(norm);
  for (const name of wanted) {
    const index = columns.findIndex((column) => norm(column) === name);
    if (index >= 0) return index;
  }
  return -1;
}

const TERM = ["pathway", "term", "description", "term_name", "gs_name", "gene_set", "geneset", "name", "native"];
const PADJ = ["padj", "p.adjust", "p_adj", "adj_p", "adj.P.Val", "adjusted_p_value", "Adjusted P-value", "fdr", "FDR q-val", "qvalue", "q_value"];
const PRAW = ["pvalue", "p.value", "p_value", "pval", "P-value", "NOM p-val"];
const EFFECT = ["effect_size", "NES", "FoldEnrichment", "fold_enrichment", "enrichment", "Odds Ratio", "odds_ratio"];
const COUNT = ["Count", "intersection_size", "overlap_size", "n_overlap"];

/** Which columns hold what, or null when the table is not a term table with p-values. */
export function detect(columns: string[]): Omit<ThresholdTable, "rows" | "unreadable"> | null {
  const term = find(columns, TERM);
  const padj = find(columns, PADJ);
  const praw = find(columns, PRAW);
  if (term < 0 || (padj < 0 && praw < 0)) return null;
  const effect = find(columns, EFFECT);
  const count = find(columns, COUNT);
  const porcupine = find(columns, ["pathway"]) === term && padj >= 0
    && find(columns, ["effect_size"]) >= 0 && find(columns, ["pc1_variance_pct"]) >= 0;
  const verdict = porcupine ? find(columns, ["significant"]) : -1;
  return {
    kind: porcupine ? "porcupine" : "enrichment",
    termColumn: columns[term],
    pColumn: columns[padj >= 0 ? padj : praw],
    adjusted: padj >= 0,
    effectColumn: effect >= 0 ? columns[effect] : null,
    effectAbsolute: effect >= 0 && norm(columns[effect]) === "nes",
    countColumn: count >= 0 ? columns[count] : null,
    verdictColumn: verdict >= 0 ? columns[verdict] : null,
  };
}

const number = (cell: string | undefined): number | null => {
  if (cell == null || cell.trim() === "") return null;
  const value = Number(cell);
  return Number.isFinite(value) ? value : null;
};

/** Read every row of a detected table. */
export function readTable(columns: string[], rows: string[][]): ThresholdTable | null {
  const spec = detect(columns);
  if (!spec) return null;
  const at = (name: string | null) => (name == null ? -1 : columns.indexOf(name));
  const term = at(spec.termColumn), p = at(spec.pColumn), effect = at(spec.effectColumn), count = at(spec.countColumn);
  const verdict = at(spec.verdictColumn);
  const observed = spec.kind === "porcupine" ? at("pc1_variance_pct") : -1;
  const expected = spec.kind === "porcupine" ? at("null_mean_pc1_variance_pct") : -1;
  const out: ThresholdRow[] = [];
  let unreadable = 0;
  for (const row of rows) {
    const pValue = number(row[p]);
    if (pValue == null || pValue < 0 || pValue > 1) { unreadable += 1; continue; }
    const size = effect >= 0 ? number(row[effect]) : null;
    let signed = size;
    if (size != null && observed >= 0 && expected >= 0) {
      const a = number(row[observed]), b = number(row[expected]);
      if (a != null && b != null) signed = a < b ? -Math.abs(size) : Math.abs(size);
    }
    const flag = verdict >= 0 ? String(row[verdict] ?? "").trim().toUpperCase() : "";
    out.push({
      term: row[term] ?? "",
      p: pValue,
      effect: size,
      signedEffect: signed,
      count: count >= 0 ? number(row[count]) : null,
      verdict: flag === "TRUE" ? true : flag === "FALSE" ? false : null,
    });
  }
  return { ...spec, rows: out, unreadable };
}

/** The test every view of the table shares, so a row is never counted one way and drawn another. */
export function passes(table: ThresholdTable, row: ThresholdRow, t: Thresholds): boolean {
  if (!(row.p < t.fdr)) return false;
  if (table.effectColumn) {
    if (row.effect == null) return false;
    const size = table.effectAbsolute ? Math.abs(row.effect) : row.effect;
    if (!(size > t.minEffect)) return false;
  }
  if (table.countColumn && t.minCount > 0) {
    if (row.count == null || row.count < t.minCount) return false;
  }
  return true;
}

export function countPassing(table: ThresholdTable, t: Thresholds): number {
  return table.rows.reduce((total, row) => total + (passes(table, row, t) ? 1 : 0), 0);
}

/** p cut-offs from 1e-6 to 1, ten per decade, with the count passing at each. */
export function curveByP(table: ThresholdTable, t: Thresholds): { at: number; count: number }[] {
  const out: { at: number; count: number }[] = [];
  for (let step = 0; step <= 60; step += 1) {
    const at = 10 ** (-6 + step / 10);
    out.push({ at, count: countPassing(table, { ...t, fdr: at }) });
  }
  return out;
}

/** Effect-size cut-offs from 0 to just past the largest effect, with the count passing at each. */
export function curveByEffect(table: ThresholdTable, t: Thresholds): { at: number; count: number }[] {
  if (!table.effectColumn) return [];
  const top = effectMax(table);
  const out: { at: number; count: number }[] = [];
  for (let step = 0; step <= 100; step += 1) {
    const at = (top * step) / 100;
    out.push({ at, count: countPassing(table, { ...t, minEffect: at }) });
  }
  return out;
}

/** The slider's end: a round number just past the largest effect in the table. */
export function effectMax(table: ThresholdTable): number {
  const sizes = table.rows.map((row) => (row.effect == null ? 0 : table.effectAbsolute ? Math.abs(row.effect) : row.effect));
  const top = Math.max(0, ...sizes);
  return top <= 0 ? 1 : Math.ceil(top * 1.05 * 10) / 10;
}

/** Thresholds to start from: the run's own when it wrote them, else what PORCUPINE and most tools default to. */
export function startingThresholds(table: ThresholdTable, run: Partial<Thresholds> | null): Thresholds {
  return {
    fdr: run?.fdr ?? 0.05,
    minEffect: run?.minEffect ?? (table.kind === "porcupine" ? 2 : 0),
    minCount: run?.minCount ?? 0,
  };
}

/**
 * The run's thresholds from a manifest's text, when it names them (PORCUPINE writes both).
 * A session folder keeps only its latest run's manifest, so one from another method is not this table's.
 */
export function runThresholds(manifestText: string, method?: string): Partial<Thresholds> | null {
  try {
    const manifest = JSON.parse(manifestText) as { method?: unknown; parameters?: Record<string, unknown> };
    if (method && String(manifest.method ?? "").toUpperCase() !== method.toUpperCase()) return null;
    const parameters = manifest.parameters ?? {};
    const fdr = Number(parameters.fdr_threshold);
    const effect = Number(parameters.min_effect_size);
    const found: Partial<Thresholds> = {};
    if (parameters.fdr_threshold != null && Number.isFinite(fdr) && fdr > 0 && fdr <= 1) found.fdr = fdr;
    if (parameters.min_effect_size != null && Number.isFinite(effect) && effect >= 0) found.minEffect = effect;
    return Object.keys(found).length ? found : null;
  } catch {
    return null;
  }
}

/** −log10 p for drawing; p = 0 (below double precision) is drawn at the cap. */
export const P_CAP = 300;
export function minusLog10(p: number): number {
  return Math.min(P_CAP, -Math.log10(Math.max(p, 10 ** -P_CAP)));
}

export function formatP(p: number): string {
  if (p === 0) return "< 1e-300";
  if (p >= 0.001) return String(Number(p.toPrecision(3)));
  const [mantissa, exponent] = p.toExponential(1).split("e");
  return `${mantissa}e${exponent}`;
}

/** Hallmark-style names read better without their collection prefix and underscores. */
export function termLabel(term: string): string {
  return term.replace(/^(HALLMARK|KEGG|REACTOME|GOBP|GOMF|GOCC|WP|BIOCARTA|PID)_/, "").replace(/_/g, " ");
}
