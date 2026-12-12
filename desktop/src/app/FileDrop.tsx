/**
 * Files dragged onto the window become paths in the message box.
 *
 * The agent reads only the project folder (mounted as /work), so a file there
 * goes in as its project-relative path. A file from elsewhere is never copied
 * silently: the window asks, and only "Copy into project" copies it into
 * data/imported/, leaving the original where it was.
 *
 * Desktop shell only: a browser does not tell a page where a dropped file lives.
 */
import { useEffect, useState } from "react";

import { insertIntoComposer, pathsText } from "../features/conversation/composerBus";
import { DroppedPath, importIntoProject, inShell, locateDropped } from "../transport/shell";

type Props = {
  onToast: (text: string) => void;
  onShowConversation: () => void;
};

export function FileDrop({ onToast, onShowConversation }: Props) {
  const [dragging, setDragging] = useState(false);
  const [outside, setOutside] = useState<DroppedPath[]>([]);
  const [copying, setCopying] = useState(false);
  const [error, setError] = useState("");

  const add = (paths: string[]) => {
    if (paths.length === 0) return;
    onShowConversation();
    insertIntoComposer({ text: pathsText(paths) });
    onToast(paths.length === 1 ? `Added ${paths[0]} to your message.` : `Added ${paths.length} paths to your message.`);
  };

  useEffect(() => {
    if (!inShell()) return;
    let stop: (() => void) | undefined;
    let cancelled = false;
    void import("@tauri-apps/api/webview").then(({ getCurrentWebview }) => getCurrentWebview().onDragDropEvent(async (event) => {
      const payload = event.payload;
      if (payload.type === "enter" || payload.type === "over") { setDragging(true); return; }
      setDragging(false);
      if (payload.type !== "drop" || payload.paths.length === 0) return;
      try {
        const located = await locateDropped(payload.paths);
        const missing = located.filter((item) => !item.exists);
        add(located.filter((item) => item.exists && item.relative).map((item) => item.relative as string));
        const away = located.filter((item) => item.exists && !item.relative);
        if (away.length > 0) { setError(""); setOutside(away); }
        if (missing.length > 0) onToast(`Could not read ${missing.map((item) => item.name).join(", ")}.`);
      } catch (problem) {
        onToast(`Could not add the dropped files: ${problem instanceof Error ? problem.message : String(problem)}`);
      }
    })).then((unlisten) => { if (cancelled) unlisten(); else stop = unlisten; }).catch(() => undefined);
    return () => { cancelled = true; stop?.(); };
  }, []);

  const copyAll = async () => {
    setCopying(true); setError("");
    const copied: string[] = [];
    try {
      for (const item of outside) copied.push(await importIntoProject(item.path));
      setOutside([]);
    } catch (problem) {
      // Keep only what is still to copy, so a retry does not copy twice.
      setOutside((items) => items.slice(copied.length));
      setError(problem instanceof Error ? problem.message : String(problem));
    } finally {
      setCopying(false);
      add(copied);
    }
  };

  return (
    <>
      {dragging ? (
        <div className="filedrop" aria-hidden="true">
          <div className="filedrop__card">Drop to add the file paths to your message</div>
        </div>
      ) : null}
      {outside.length > 0 ? (
        <div className="filedrop__backdrop">
          <div className="filedrop__dialog" role="dialog" aria-modal="true" aria-labelledby="filedrop-title">
            <h2 id="filedrop-title" className="filedrop__title">
              {outside.length === 1 ? "This file is" : "These files are"} outside the NetZoo project folder
            </h2>
            <p className="filedrop__note">
              NetZoo can only read files inside its project folder. Copy {outside.length === 1 ? "it" : "them"} into
              {" "}<code>data/imported/</code>? The original stays where it is.
            </p>
            <ul className="filedrop__list">
              {outside.map((item) => <li key={item.path} title={item.path}>{item.name}{item.isDir ? " (folder)" : ""}<span>{item.path}</span></li>)}
            </ul>
            {error ? <p className="filedrop__error" role="alert">{error}</p> : null}
            <div className="filedrop__actions">
              <button className="btn" type="button" disabled={copying} onClick={() => setOutside([])}>Cancel</button>
              <button className="btn btn--primary" type="button" disabled={copying} onClick={() => void copyAll()}>
                {copying ? "Copying…" : "Copy into project"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
