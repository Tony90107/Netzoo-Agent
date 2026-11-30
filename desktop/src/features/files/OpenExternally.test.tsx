import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";

import { OpenExternally } from "./OpenExternally";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));

afterEach(() => {
  cleanup(); vi.clearAllMocks();
  delete (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__;
});

describe("opening an output in another app", () => {
  it("draws nothing outside the desktop shell", () => {
    const { container } = render(<OpenExternally path="outputs/run/table.tsv" />);
    expect(container.innerHTML).toBe("");
  });

  it("asks the shell to open the file, or to show it in Finder", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    vi.mocked(invoke).mockResolvedValue(undefined);
    render(<OpenExternally path="outputs/run/table.tsv" />);
    fireEvent.click(screen.getByRole("button", { name: "Open table.tsv in its app" }));
    fireEvent.click(screen.getByRole("button", { name: "Show table.tsv in Finder" }));
    expect(invoke).toHaveBeenNthCalledWith(1, "open_output_file", { path: "outputs/run/table.tsv", reveal: false });
    expect(invoke).toHaveBeenNthCalledWith(2, "open_output_file", { path: "outputs/run/table.tsv", reveal: true });
  });

  it("says why when the shell cannot open it", async () => {
    (window as unknown as Record<string, unknown>).__TAURI_INTERNALS__ = {};
    vi.mocked(invoke).mockRejectedValue("No app on this computer opens this kind of file. Use Show in Finder, then Open With.");
    render(<OpenExternally path="outputs/run/table.tsv" compact />);
    expect(screen.queryByRole("button", { name: "Show table.tsv in Finder" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open table.tsv in its app" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("No app on this computer"));
  });
});
