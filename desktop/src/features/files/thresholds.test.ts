import { describe, expect, it } from "vitest";

import { PORCUPINE_TCGA_OV } from "./__fixtures__/porcupineTcgaOv";
import {
  countPassing,
  curveByEffect,
  curveByP,
  detect,
  formatP,
  readTable,
  runThresholds,
  startingThresholds,
  termLabel,
} from "./thresholds";

const lines = PORCUPINE_TCGA_OV.trim().split("\n").map((line) => line.split("\t"));
const [columns, ...rows] = lines;

describe("PORCUPINE pathway table", () => {
  const table = readTable(columns, rows)!;

  it("is read with PORCUPINE's own columns", () => {
    expect(table.kind).toBe("porcupine");
    expect(table.pColumn).toBe("padj");
    expect(table.effectColumn).toBe("effect_size");
    expect(table.rows).toHaveLength(50);
  });

  it("marks exactly the run's significant pathways at the run's thresholds", () => {
    const t = startingThresholds(table, runThresholds('{"parameters": {"fdr_threshold": 0.05, "min_effect_size": 2.0}}'));
    expect(t).toEqual({ fdr: 0.05, minEffect: 2, minCount: 0 });
    expect(countPassing(table, t)).toBe(17);
    const disagree = table.rows.filter((row) => row.verdict !== null && row.verdict !== (row.p < 0.05 && (row.effect ?? 0) > 2));
    expect(disagree).toHaveLength(0);
  });

  it("counts other effect-size thresholds as the run's table implies", () => {
    const base = { fdr: 0.05, minEffect: 2, minCount: 0 };
    expect(countPassing(table, { ...base, minEffect: 0 })).toBe(24);
    expect(countPassing(table, { ...base, minEffect: 1.5 })).toBe(18);
    expect(countPassing(table, { ...base, minEffect: 3 })).toBe(15);
    const curve = curveByEffect(table, base);
    expect(curve[0]).toEqual({ at: 0, count: 24 });
    expect(curve[curve.length - 1].count).toBe(0);
  });

  it("gives below-null pathways their sign back", () => {
    const xenobiotic = table.rows.find((row) => row.term === "HALLMARK_XENOBIOTIC_METABOLISM")!;
    expect(xenobiotic.effect).toBeGreaterThan(3);
    expect(xenobiotic.signedEffect).toBeLessThan(-3);
    // PORCUPINE tests |d|, so with no p cut-off the three below-null pathways past 3 count too.
    expect(countPassing(table, { fdr: 1.01, minEffect: 3, minCount: 0 })).toBe(18);
  });

  it("counts every p cut-off from 1e-6 to 1", () => {
    const curve = curveByP(table, { fdr: 0.05, minEffect: 2, minCount: 0 });
    expect(curve).toHaveLength(61);
    expect(curve[0].count).toBe(17);
    expect(curve[60].count).toBe(17);
  });
});

describe("other term tables", () => {
  it("reads clusterProfiler's columns, with Count as the gene-count threshold", () => {
    const spec = detect(["ID", "Description", "GeneRatio", "BgRatio", "pvalue", "p.adjust", "qvalue", "geneID", "Count"]);
    expect(spec).toMatchObject({ kind: "enrichment", termColumn: "Description", pColumn: "p.adjust", adjusted: true, effectColumn: null, countColumn: "Count" });
    const table = readTable(["Description", "p.adjust", "Count"], [["a", "0.01", "3"], ["b", "0.2", "9"], ["c", "NA", "4"]])!;
    expect(table.unreadable).toBe(1);
    expect(countPassing(table, { fdr: 0.05, minEffect: 0, minCount: 0 })).toBe(1);
    expect(countPassing(table, { fdr: 0.05, minEffect: 0, minCount: 5 })).toBe(0);
    expect(startingThresholds(table, null)).toEqual({ fdr: 0.05, minEffect: 0, minCount: 0 });
  });

  it("reads GSEA's NES by its size, either sign", () => {
    const table = readTable(["NAME", "NES", "NOM p-val", "FDR q-val"], [["up", "2.1", "0", "0.01"], ["down", "-2.4", "0", "0.02"], ["weak", "1.1", "0.2", "0.3"]])!;
    expect(table.pColumn).toBe("FDR q-val");
    expect(table.effectAbsolute).toBe(true);
    expect(countPassing(table, { fdr: 0.05, minEffect: 2, minCount: 0 })).toBe(2);
  });

  it("falls back to raw p-values and says so", () => {
    const table = readTable(["term", "pvalue"], [["a", "0.001"]])!;
    expect(table.adjusted).toBe(false);
  });

  it("leaves tables without terms or p-values alone", () => {
    expect(detect(["tf", "gene", "weight"])).toBeNull();
    expect(detect(["id", "baseMean", "log2FoldChange", "padj"])).toBeNull();
    expect(detect(["pathway", "pc1_variance_pct"])).toBeNull();
  });
});

describe("helpers", () => {
  it("ignores manifests without thresholds and nonsense values", () => {
    expect(runThresholds('{"parameters": {"n_permutations": 1000}}')).toBeNull();
    expect(runThresholds('{"parameters": {"fdr_threshold": 7}}')).toBeNull();
    expect(runThresholds("not json")).toBeNull();
    // The folder's manifest belongs to a later SCORPION run, not to this table.
    expect(runThresholds('{"method": "SCORPION", "parameters": {"fdr_threshold": 0.1}}', "PORCUPINE")).toBeNull();
    expect(runThresholds('{"method": "PORCUPINE", "parameters": {"fdr_threshold": 0.1}}', "PORCUPINE")).toEqual({ fdr: 0.1 });
  });

  it("formats p-values and Hallmark names for reading", () => {
    expect(formatP(0)).toBe("< 1e-300");
    expect(formatP(0.0421)).toBe("0.0421");
    expect(formatP(4.2e-266)).toBe("4.2e-266");
    expect(termLabel("HALLMARK_E2F_TARGETS")).toBe("E2F TARGETS");
    expect(termLabel("GO:0006955 immune response")).toBe("GO:0006955 immune response");
  });
});
