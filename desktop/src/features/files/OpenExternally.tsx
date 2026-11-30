/**
 * Open an output file outside the window: in the app the computer uses for
 * its type (Excel or Numbers for a .csv/.tsv table), or shown in Finder.
 *
 * The in-window preview is capped and set in small type; a real result table
 * reads better in a spreadsheet. Only the desktop shell can do this, so in a
 * plain browser (and in tests without the shell) nothing is drawn.
 */
import { useState } from "react";

import { canOpenExternally, openOutputExternally } from "../../transport/files";

export function OpenExternally({ path, compact = false }: { path: string; compact?: boolean }) {
  const [error, setError] = useState("");
  if (!canOpenExternally()) return null;
  const run = (reveal: boolean) => {
    setError("");
    openOutputExternally(path, reveal).catch((problem) =>
      setError(problem instanceof Error ? problem.message : String(problem)));
  };
  const name = path.split("/").pop() ?? path;
  return (
    <span className={compact ? "ox ox--compact" : "ox"}>
      <button type="button" className="ox__btn" onClick={() => run(false)}
        aria-label={`Open ${name} in its app`}
        title="Open in the app your computer uses for this file type (Excel or Numbers for tables)">
        {compact ? "Open ↗" : "Open in app ↗"}
      </button>
      {compact ? null : (
        <button type="button" className="ox__btn" onClick={() => run(true)}
          aria-label={`Show ${name} in Finder`} title="Show this file in Finder">
          Show in Finder
        </button>
      )}
      {error ? <span className="ox__error" role="alert">{error}</span> : null}
    </span>
  );
}
