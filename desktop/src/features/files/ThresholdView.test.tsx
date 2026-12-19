import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FilesPane } from "./FilesPane";
import { PORCUPINE_TCGA_OV } from "./__fixtures__/porcupineTcgaOv";
import { listDirectory, listSessionOutputs, previewFile, type Preview } from "../../transport/files";

vi.mock("../../transport/files", async (original) => ({
  ...(await original<typeof import("../../transport/files")>()),
  listDirectory: vi.fn(), previewFile: vi.fn(), listSessionOutputs: vi.fn(),
}));
const config = { token: "t", port: 8765, baseUrl: "http://127.0.0.1:8765", socketUrl: "ws://127.0.0.1:8765" };
const [columns, ...rows] = PORCUPINE_TCGA_OV.trim().split("\n").map((line) => line.split("\t"));
const base: Preview = {
  path: "outputs/demo/porcupine_pathways.tsv", host_path: "/p/outputs/demo/porcupine_pathways.tsv", kind: "table", size_bytes: 4415,
  truncated: false, columns, rows, text: "", arrays: [], note: "", offset: 0, next_offset: null, version: "v1", total_columns: columns.length,
};
const manifest = JSON.stringify({ method: "PORCUPINE", parameters: { fdr_threshold: 0.05, min_effect_size: 2.0, n_permutations: 1000 } });

beforeEach(() => {
  vi.mocked(listSessionOutputs).mockResolvedValue({ sessions: [], other_files: 1 });
  vi.mocked(listDirectory).mockResolvedValue({ path: "outputs/demo", host_path: "/p/outputs/demo", total: 2, offset: 0, limit: 100, has_more: false,
    entries: [
      { name: "porcupine_pathways.tsv", path: "outputs/demo/porcupine_pathways.tsv", kind: "file", size_bytes: 4415, modified_at: 0 },
      { name: "lioness.tsv", path: "outputs/demo/lioness.tsv", kind: "file", size_bytes: 10, modified_at: 0 },
    ] });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

async function openFile(name: string) {
  render(<FilesPane config={config} />);
  fireEvent.click(screen.getByRole("button", { name: "Folders" }));
  fireEvent.click(await screen.findByText(name));
}

describe("threshold view in the Outputs pane", () => {
  it("opens a PORCUPINE pathway table at the run's thresholds and recounts as they move", async () => {
    // The first page holds 30 rows; the view reads the rest itself.
    vi.mocked(previewFile).mockImplementation(async (_config, path, offset = 0) => {
      if (path.endsWith("manifest.json")) return { ...base, path, kind: "text", text: manifest, columns: [], rows: [] };
      return offset === 0 ? { ...base, rows: rows.slice(0, 30), next_offset: 3000, truncated: true } : { ...base, rows: rows.slice(30), offset: 3000 };
    });
    await openFile("porcupine_pathways.tsv");
    fireEvent.click(await screen.findByRole("button", { name: "Thresholds" }));
    const lead = await screen.findByText((_, node) => node?.classList.contains("tv__lead") ?? false);
    expect(lead.textContent).toMatch(/^17 of 50 pathways pass: padj below 0\.05, effect_size above 2\.0\./);
    expect(previewFile).toHaveBeenCalledWith(config, "outputs/demo/porcupine_pathways.tsv", 3000, "v1");
    expect(previewFile).toHaveBeenCalledWith(config, "outputs/demo/manifest.json");
    expect(screen.getByText(/the view marks the same rows as the run's significant column/)).toBeTruthy();
    // No page buttons in this view: it shows every row.
    expect(screen.queryByRole("button", { name: "Next page" })).toBeNull();

    fireEvent.change(screen.getByRole("slider", { name: "Effect size threshold" }), { target: { value: "3" } });
    await waitFor(() => expect(lead.textContent).toMatch(/^15 of 50 pathways pass/));
    fireEvent.change(screen.getByRole("combobox", { name: "p-value threshold" }), { target: { value: "0.001" } });
    expect(lead.textContent).toMatch(/^15 of 50 pathways pass: padj below 0\.001/);
    fireEvent.click(screen.getByRole("button", { name: "Back to the run's thresholds" }));
    expect(lead.textContent).toMatch(/^17 of 50/);
    expect(screen.getAllByText("✓ yes")).toHaveLength(17);
  });

  it("offers no threshold view for a table without terms and p-values", async () => {
    vi.mocked(previewFile).mockResolvedValue({ ...base, path: "outputs/demo/lioness.tsv", columns: ["tf", "gene", "weight"], rows: [["A", "B", "0.1"]] });
    await openFile("lioness.tsv");
    await screen.findByText("weight");
    expect(screen.queryByRole("button", { name: "Thresholds" })).toBeNull();
  });
});
