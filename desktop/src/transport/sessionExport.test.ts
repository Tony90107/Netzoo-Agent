import { expect, it } from "vitest";

import { documentFromEntries, exportStem, sessionMarkdown } from "./sessionExport";

it("writes a session as Markdown with only what it recorded", () => {
  const doc = documentFromEntries("abc123", [
    { kind: "user", id: 1, text: "Build a PANDA network\nfor lung", action: "message" },
    { kind: "user", id: 2, text: "Requested execution of plan 0123.", action: "confirmation" },
    { kind: "agent", id: 3, text: "Here is the plan." },
    { kind: "error", id: 4, errorType: "ModelRefusal", text: "No answer." },
  ], { name: "Lung PANDA", tags: ["lung"], notes: "first try", models: { response: "openai/gpt-4o-mini" } });
  const text = sessionMarkdown(doc, new Date("2026-12-02T10:30:00Z"));
  expect(text.startsWith("# Lung PANDA\n")).toBe(true);
  expect(text).toContain("- Model: response: openai/gpt-4o-mini");
  expect(text).toContain("- Tags: lung");
  expect(text).toContain("## Notes\n\nfirst try");
  expect(text).toContain("### You\n\n> Build a PANDA network\n> for lung");
  expect(text).toContain("_Requested execution of plan 0123._");
  expect(text).toContain("### NetZoo\n\nHere is the plan.");
  expect(text).toContain("**Error (ModelRefusal):** No answer.");
  expect(text).toContain("- Exported: 2026-12-02 10:30 UTC");
  expect(exportStem(doc)).toBe("netzoo-Lung-PANDA");
  expect(exportStem({ ...doc, name: "肺癌" })).toBe("netzoo-abc123");
});
