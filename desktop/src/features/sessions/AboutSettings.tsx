import { useEffect, useState } from "react";

import { AppInfo, appInfo, inShell } from "../../transport/shell";

/** Version and system facts, and the one-click diagnostics file for asking for help. */
export function AboutSettings({ onExportDiagnostics }: { onExportDiagnostics?: () => Promise<string> }) {
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (inShell()) appInfo().then(setInfo).catch(() => undefined);
  }, []);

  const exportNow = async () => {
    if (!onExportDiagnostics) return;
    setBusy(true); setStatus("Collecting… (Docker can take up to half a minute)");
    try { setStatus(`Saved to ${await onExportDiagnostics()}`); }
    catch (problem) { setStatus(`Export failed: ${problem instanceof Error ? problem.message : String(problem)}`); }
    finally { setBusy(false); }
  };

  return <div className="set__group about-settings">
    <h2 className="set__title">About</h2>
    {inShell() ? (
      <table className="set__table">
        <tbody>
          <tr><td className="set__key">App</td><td className="set__value">{info ? `${info.name} ${info.version}` : "…"}</td></tr>
          <tr><td className="set__key">System</td><td className="set__value">{info ? `${info.os} · ${info.arch}` : "…"}</td></tr>
          <tr><td className="set__key">Project folder</td><td className="set__value">{info?.projectRoot ?? "…"}</td></tr>
          <tr><td className="set__key">Tauri</td><td className="set__value">{info?.tauriVersion ?? "…"}</td></tr>
        </tbody>
      </table>
    ) : <p className="set__note">Running in a browser. Version details and diagnostics export are in the desktop app.</p>}
    {inShell() && onExportDiagnostics ? <>
      <div className="about-settings__row">
        <button className="btn btn--small" type="button" disabled={busy} onClick={() => void exportNow()}>Export diagnostics…</button>
      </div>
      <p className="set__note">
        Writes one text file to Downloads for whoever helps you with a problem: app and system versions, the environment
        check, the NetZoo container&apos;s status and its last 400 log lines, and error messages from this session.
        Your messages and the agent&apos;s replies are not included, but the container log can name files and methods.
        Keys and the session token are blanked out. Nothing is sent anywhere.
      </p>
    </> : null}
    {status ? <p role="status" className="log__feedback">{status}</p> : null}
  </div>;
}
