import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { Conversation } from "../features/conversation/Conversation";
import { Markdown } from "../features/conversation/Markdown";
import { CommandPalette, PaletteCommand } from "../features/palette/CommandPalette";
import { FilesPane } from "../features/files/FilesPane";
import { EnvironmentPane } from "../features/help/EnvironmentPane";
import { NetZooPyGuide } from "../features/help/NetZooPyGuide";
import { PlanPane } from "../features/plan/PlanPane";
import { CompareView } from "../features/sessions/CompareView";
import { NewSessionDialog } from "../features/sessions/NewSessionDialog";
import { NotesButton, SessionName } from "../features/sessions/SessionDetails";
import { SessionsPane } from "../features/sessions/SessionsPane";
import { SettingsView } from "../features/sessions/SettingsView";
import { TagEditor } from "../features/sessions/TagEditor";
import { TranscriptView } from "../features/sessions/TranscriptView";
import { ModelSwitch } from "../features/sessions/ModelSwitch";
import { Timeline } from "../features/timeline/Timeline";
import {
  DaemonConfig,
  DaemonFault,
  Phase,
  startDaemon,
  stopDaemon,
} from "../transport/daemon";
import { exportLog, printWindow } from "../transport/export";
import { readDetails, readTranscript } from "../transport/files";
import { SessionDocument, documentFromEntries, documentFromTranscript, exportStem, sessionMarkdown } from "../transport/sessionExport";
import {
  NewSessionOptions,
  SessionSocket,
  SessionState,
  createSession,
  emptySession,
} from "../transport/session";
import { Icon } from "../components/Icon";
import { Splitter, usePaneSize } from "./Splitter";
import { Startup } from "./Startup";
import { commandKey, isMac, shortcut } from "./platform";
import { FileDrop } from "./FileDrop";
import { windowReport } from "./diagnostics";
import { exportDiagnostics, inShell as inDesktopShell } from "../transport/shell";
import { FIND_FOCUS } from "../features/conversation/FindBar";
import { useAttention } from "./useAttention";
import { inShell, setZoom, stepZoom, zoomKey, zoomLevel, zoomPercent } from "./zoom";

type LayoutChoice = "auto" | "focus" | "inspector";
function savedLayout(): LayoutChoice {
  try { const value = localStorage.getItem("netzoo.layout.view"); return value === "focus" || value === "inspector" ? value : "auto"; }
  catch { return "auto"; }
}

function connectionText(session: SessionState | null): string {
  if (!session) return "Connecting…";
  switch (session.connection) {
    case "open":
      return `Connected · ${session.sessionId}`;
    case "reconnecting":
      return "Reconnecting…";
    case "closed":
      return session.closedReason ?? "Disconnected.";
    default:
      return "Connecting…";
  }
}

/** Stop a daemon session's worker; its checkpoint stays resumable. */
function retireSession(config: DaemonConfig, sessionId: string) {
  void fetch(`${config.baseUrl}/v1/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE", headers: { Authorization: `Bearer ${config.token}` },
  }).catch(() => undefined);
}

function StatusBar({
  session,
  onNewSession,
}: {
  session: SessionState | null;
  onNewSession: () => void;
}) {
  const usage = session?.usage;
  return (
    <footer className="statusbar">
      <span
        className={`statusbar__dot${
          session?.connection === "open"
            ? ""
            : session?.connection === "reconnecting"
              ? " is-warn"
              : " is-idle"
        }`}
        aria-hidden="true"
      />
      <span>{connectionText(session)}</span>
      {session?.missedEvents ? (
        <span
          className="statusbar__warn"
          title="The daemon could only replay its most recent events, so the timeline above is missing part of this run."
        >
          timeline incomplete
        </span>
      ) : null}
      {session?.connection === "closed" ? (
        <button className="btn btn--quiet btn--small" type="button" onClick={onNewSession}>
          Start a new session
        </button>
      ) : null}
      <span className="statusbar__spacer" />
      {usage ? (
        <span title="Tokens the current request has used, out of its budget. The session list shows each session's total.">
          {usage.total_tokens.toLocaleString()} / {usage.budget_tokens.toLocaleString()} tokens
        </span>
      ) : null}
    </footer>
  );
}

export function App() {
  const [phase, setPhase] = useState<Phase>({ name: "idle" });
  const [outputPath, setOutputPath] = useState<string | undefined>();
  const [historyOutputPath, setHistoryOutputPath] = useState<string | null>(null);
  const [outputReturn, setOutputReturn] = useState<"conversation" | "activity" | null>(null);
  const [layout, setLayout] = useState<LayoutChoice>(savedLayout);
  const [startupEnvironment, setStartupEnvironment] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [settingsTab, setSettingsTab] = useState<"settings" | "environment">("settings");
  const [centerTab, setCenterTab] = useState<"conversation" | "outputs" | "guide" | "activity">("conversation");
  // An earlier session being read. Reading one never touches the live session.
  const [viewingSessionId, setViewingSessionId] = useState<string | null>(null);
  const [compareIds, setCompareIds] = useState<string[] | null>(null);
  const [newSessionOpen, setNewSessionOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  // The session rendered for the print dialog; hidden on screen.
  const [printText, setPrintText] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [findOpen, setFindOpen] = useState(false);
  const conversationShown = useRef(false);
  const [sessionTags, setSessionTags] = useState<string[]>([]);
  const [sessionModel, setSessionModel] = useState<string>("");
  const [sessionName, setSessionName] = useState("");
  const [sessionNotes, setSessionNotes] = useState("");
  // Bumped when a name, notes or tags are saved, so the session list re-reads them.
  const [metaRevision, setMetaRevision] = useState(0);
  const metaChanged = useCallback(() => setMetaRevision((value) => value + 1), []);

  // Pane sizes, remembered per divider. Minimums keep any pane from being
  // dragged out of existence.
  const [sidebarWidth, setSidebarWidth] = usePaneSize("sidebar", 260, 200, 520);
  const [inspectorWidth, setInspectorWidth] = usePaneSize("inspector", 340, 260, 760);
  const [planHeight, setPlanHeight] = usePaneSize("plan", 330, 120, 1000);
  const [session, setSession] = useState<SessionState | null>(null);
  const socket = useRef<SessionSocket | null>(null);
  const live = useRef<{ id: string; busy: boolean } | null>(null);
  useEffect(() => { live.current = session ? { id: session.sessionId, busy: session.busy } : null; }, [session]);
  const connectionGeneration = useRef(0);
  const inspectorShown = useRef(false);
  useAttention(session);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5_000);
    return () => clearTimeout(timer);
  }, [toast]);
  // Print once the sheet is on the page; drop it after the dialog closes.
  useEffect(() => {
    if (printText === null) return;
    const done = () => setPrintText(null);
    window.addEventListener("afterprint", done);
    const timer = setTimeout(() => { void printWindow().catch((problem) => setToast(`Could not open the print dialog: ${String(problem)}`)); }, 50);
    return () => { clearTimeout(timer); window.removeEventListener("afterprint", done); };
  }, [printText]);
  const startedAt = useRef(0);

  const connect = useCallback(async (resume?: string, options: NewSessionOptions = {}) => {
    // The session being left: its worker is retired once the next one starts,
    // unless it is mid-turn. Its checkpoint is saved after every turn, so it
    // resumes under the same id; leaving it alive only held a process open
    // until the 30-minute idle reaper.
    const leaving = live.current;
    setHistoryOutputPath(null); setOutputReturn(null); setViewingSessionId(null); setShowSettings(false);
    setCompareIds(null); setSessionTags(options.tags ?? []); setSessionModel(options.model ?? "");
    setSessionName(options.name ?? ""); setSessionNotes("");
    const generation = ++connectionGeneration.current;
    socket.current?.close();
    socket.current = null;
    startedAt.current = Date.now();
    setPhase({ name: "starting", step: "Starting", sinceMs: 0 });
    try {
      const { config } = await startDaemon((step) =>
        generation === connectionGeneration.current && setPhase({
          name: "starting",
          step,
          sinceMs: Date.now() - startedAt.current,
        }),
      );
      if (generation !== connectionGeneration.current) return;
      const sessionId = await createSession(config, resume, options);
      if (leaving && !leaving.busy && leaving.id !== sessionId) retireSession(config, leaving.id);
      if (generation !== connectionGeneration.current) {
        // This launch created the unused session. Retire it without touching
        // the current one or the daemon shared by the desktop shell.
        retireSession(config, sessionId);
        return;
      }
      setSession(emptySession(sessionId));
      // A resumed session keeps its name, notes, tags and model: read them
      // back rather than starting the header empty (and letting a new tag
      // replace the ones it already had).
      void readDetails(config, sessionId).then((details) => {
        if (generation !== connectionGeneration.current) return;
        // A daemon from before a field existed leaves it out; never pass undefined on.
        setSessionTags(details.tags ?? []); setSessionName(details.name ?? ""); setSessionNotes(details.notes ?? "");
        // After a mid-conversation switch the session resumes on the model it switched to.
        const models = details.current_models?.response ? details.current_models : details.models;
        if (models?.response) setSessionModel(models.response);
      }).catch(() => undefined);
      socket.current = new SessionSocket(config, sessionId, (apply) =>
        setSession((current) => (current?.sessionId === sessionId ? apply(current) : current)),
      );
      socket.current.open();
      setPhase({ name: "ready", config, tookMs: Date.now() - startedAt.current });
    } catch (fault) {
      if (generation !== connectionGeneration.current) return;
      setPhase({
        name: "failed",
        fault: fault as DaemonFault,
        tookMs: Date.now() - startedAt.current,
      });
    }
  }, []);

  useEffect(() => {
    void connect();
    const onUnload = () => {
      socket.current?.close();
      void stopDaemon();
    };
    window.addEventListener("beforeunload", onUnload);
    return () => {
      connectionGeneration.current += 1;
      socket.current?.close();
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [connect]);

  // Shortcuts on the platform's command key (⌘ on macOS, Ctrl on Windows/Linux):
  // K palette, N new session, 1-4 views, \\ inspector, comma settings, F search,
  // and in the desktop shell + / − / 0 zoom (a browser tab zooms on its own).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const zoom = inShell() ? zoomKey(event) : null;
      if (zoom) {
        event.preventDefault();
        const level = zoom === "reset" ? 1 : stepZoom(zoomLevel(), zoom === "in" ? 1 : -1);
        setZoom(level);
        setToast(`Zoom ${zoomPercent(level)}`);
        return;
      }
      const searchSessions = () => document.querySelector<HTMLInputElement>(".sl__search input")?.focus();
      // ⇧⌘F (Ctrl+Shift+F): the session list's search, which ⌘F used to open.
      if (event.shiftKey && !event.altKey && (isMac() ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey) && event.key.toLowerCase() === "f") {
        event.preventDefault();
        searchSessions();
        return;
      }
      if (!commandKey(event)) return;
      const views = ["conversation", "outputs", "activity", "guide"] as const;
      const key = event.key.toLowerCase();
      const index = Number(event.key) - 1;
      if (key === "k") setPaletteOpen((value) => !value);
      else if (key === "n") setNewSessionOpen(true);
      else if (event.key === ",") { setViewingSessionId(null); setCompareIds(null); setSettingsTab("settings"); setShowSettings((value) => !value); }
      else if (event.key === "\\") {
        const next: LayoutChoice = inspectorShown.current ? "focus" : "inspector";
        setLayout(next);
        try { localStorage.setItem("netzoo.layout.view", next); } catch { /* Keep the choice for this window. */ }
      }
      else if (key === "f") {
        // ⌘F finds in the conversation on screen; elsewhere it searches sessions.
        if (conversationShown.current) { setFindOpen(true); window.dispatchEvent(new Event(FIND_FOCUS)); }
        else searchSessions();
      }
      else if (index >= 0 && index < views.length) {
        setShowSettings(false); setViewingSessionId(null); setCompareIds(null); setHistoryOutputPath(null); setOutputReturn(null);
        if (views[index] === "outputs") setOutputPath(undefined);
        setCenterTab(views[index]);
      } else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (phase.name !== "ready" || !session) {
    return startupEnvironment ? (
      <div className="startup-environment"><EnvironmentPane config={null} onClose={() => setStartupEnvironment(false)} /></div>
    ) : <Startup phase={phase} onRetry={connect} onEnvironment={() => setStartupEnvironment(true)} />;
  }

  const plan = session.view?.plan ?? null;
  const inspectorVisible = layout === "inspector" || (layout === "auto" && !showSettings && !viewingSessionId && !compareIds && centerTab === "conversation");
  inspectorShown.current = inspectorVisible;
  conversationShown.current = !showSettings && !viewingSessionId && !compareIds && centerTab === "conversation";
  const openSession = (sessionId: string) => {
    setShowSettings(false); setCompareIds(null); setHistoryOutputPath(null); setOutputReturn(null);
    if (sessionId === session.sessionId) { setViewingSessionId(null); setCenterTab("conversation"); return; }
    setCenterTab("conversation"); setViewingSessionId(sessionId);
  };
  const openLiveOutput = (path: string, from: "conversation" | "activity") => {
    setViewingSessionId(null); setShowSettings(false); setHistoryOutputPath(null);
    setOutputPath(path); setOutputReturn(from); setCenterTab("outputs");
  };
  const showView = (view: "conversation" | "outputs" | "activity" | "guide") => {
    setShowSettings(false); setViewingSessionId(null); setCompareIds(null); setHistoryOutputPath(null); setOutputReturn(null);
    if (view === "outputs") setOutputPath(undefined);
    setCenterTab(view);
  };
  const setInspector = (show: boolean) => {
    const value: LayoutChoice = show ? "inspector" : "focus"; setLayout(value);
    try { localStorage.setItem("netzoo.layout.view", value); } catch { /* Keep the choice for this window. */ }
  };
  const openSettings = (tab: "settings" | "environment") => {
    setViewingSessionId(null); setCompareIds(null); setHistoryOutputPath(null); setOutputReturn(null);
    setSettingsTab(tab); setShowSettings(true);
  };
  /** The session on screen: the saved one being read, else the live one. */
  const exportDocument = async (): Promise<SessionDocument> => viewingSessionId
    ? documentFromTranscript(await readTranscript(phase.config, viewingSessionId))
    : documentFromEntries(session.sessionId, session.entries, {
      name: sessionName, notes: sessionNotes, tags: sessionTags,
      models: session.models ?? (sessionModel ? { response: sessionModel } : undefined),
    });
  const exportSession = async (format: "md" | "pdf") => {
    setExportOpen(false);
    try {
      const doc = await exportDocument();
      if (doc.turns.length === 0) { setToast("This session has no messages to export yet."); return; }
      const text = sessionMarkdown(doc);
      if (format === "pdf") setPrintText(text);
      else setToast(await exportLog(text, "md", exportStem(doc)));
    } catch (problem) {
      setToast(`Export failed: ${problem instanceof Error ? problem.message : String(problem)}`);
    }
  };
  const exportDiagnosticsFile = () => exportDiagnostics(windowReport(session, { daemon: phase.config.baseUrl }));
  const canExport = !showSettings && !compareIds;
  const paletteCommands: PaletteCommand[] = [
    { id: "new", group: "Actions", label: "New session…", hint: shortcut("N"), run: () => setNewSessionOpen(true) },
    { id: "view-conversation", group: "Go to", label: "Conversation", hint: shortcut("1"), run: () => showView("conversation") },
    { id: "view-outputs", group: "Go to", label: "Outputs", hint: shortcut("2"), keywords: "files results", run: () => showView("outputs") },
    { id: "view-activity", group: "Go to", label: "Activity", hint: shortcut("3"), keywords: "log steps description", run: () => showView("activity") },
    { id: "view-guide", group: "Go to", label: "Method guide", hint: shortcut("4"), keywords: "help methods", run: () => showView("guide") },
    { id: "settings", group: "Go to", label: "Settings", hint: shortcut(","), keywords: "preferences provider model key", run: () => openSettings("settings") },
    { id: "environment", group: "Go to", label: "Environment check", keywords: "docker doctor", run: () => openSettings("environment") },
    { id: "inspector", group: "Actions", label: inspectorVisible ? "Hide inspector" : "Show inspector", hint: shortcut("\\"), keywords: "plan panel", run: () => setInspector(!inspectorVisible) },
    ...(inShell() ? [
      { id: "zoom-in", group: "View", label: "Zoom in", hint: shortcut("+"), keywords: "bigger larger text font size", run: () => { const level = stepZoom(zoomLevel(), 1); setZoom(level); setToast(`Zoom ${zoomPercent(level)}`); } },
      { id: "zoom-out", group: "View", label: "Zoom out", hint: shortcut("−"), keywords: "smaller text font size", run: () => { const level = stepZoom(zoomLevel(), -1); setZoom(level); setToast(`Zoom ${zoomPercent(level)}`); } },
      { id: "zoom-reset", group: "View", label: "Actual size", hint: shortcut("0"), keywords: "zoom reset 100% text font size", run: () => { setZoom(1); setToast("Zoom 100%"); } },
    ] : []),
    { id: "find", group: "Actions", label: "Find in conversation", hint: shortcut("F"), keywords: "search text", run: () => { showView("conversation"); setFindOpen(true); setTimeout(() => window.dispatchEvent(new Event(FIND_FOCUS)), 0); } },
    { id: "search", group: "Actions", label: "Search sessions", hint: isMac() ? "⇧⌘F" : "Ctrl+Shift+F", keywords: "find", run: () => setTimeout(() => document.querySelector<HTMLInputElement>(".sl__search input")?.focus(), 0) },
    { id: "about", group: "Go to", label: "About NetZoo Agent", keywords: "version info", run: () => openSettings("settings") },
    ...(inDesktopShell() ? [
      { id: "diagnostics", group: "Actions", label: "Export diagnostics…", keywords: "bug report problem logs help support", run: () => { setToast("Collecting diagnostics…"); exportDiagnosticsFile().then((path) => setToast(`Diagnostics saved to ${path}`)).catch((problem) => setToast(`Export failed: ${problem instanceof Error ? problem.message : String(problem)}`)); } },
    ] : []),
    ...(canExport ? [
      { id: "export-md", group: "Actions", label: "Export session as Markdown", keywords: "save report download", run: () => void exportSession("md") },
      { id: "export-pdf", group: "Actions", label: "Export session as PDF…", keywords: "print report", run: () => void exportSession("pdf") },
    ] : []),
  ];

  return (
    <div
      className="shell"
      style={{
        gridTemplateColumns: `${sidebarWidth}px 5px minmax(0, 1fr)${inspectorVisible ? ` 5px ${inspectorWidth}px` : ""}`,
      }}
    >
      <aside className="sidebar" style={{ width: sidebarWidth }}>
        <div className="sidebar__brand" data-tauri-drag-region>
          <span className="sidebar__title" data-tauri-drag-region>NetZoo</span>
          <button
            className="icon-btn"
            type="button"
            aria-label="New session"
            title={`New session (${shortcut("N")}): give it a name, a model and tags`}
            onClick={() => setNewSessionOpen(true)}
          >
            <Icon name="compose" />
          </button>
        </div>
        <SessionsPane
          config={phase.config}
          currentId={session.sessionId}
          selectedId={viewingSessionId}
          refreshToken={session.busy}
          changeToken={metaRevision}
          onOpen={(sessionId) => {
            setShowSettings(false); setCompareIds(null);
            setCenterTab("conversation");
            setViewingSessionId(sessionId);
            setHistoryOutputPath(null); setOutputReturn(null);
          }}
          onCompare={(sessionIds) => {
            setShowSettings(false); setViewingSessionId(null); setHistoryOutputPath(null); setOutputReturn(null);
            setCompareIds(sessionIds);
          }}
          onResume={(sessionId) => {
            setViewingSessionId(null);
            setCenterTab("conversation");
            socket.current?.close();
            void connect(sessionId);
          }}
        />
        <nav className="sidebar__links">
          <button
            type="button"
            aria-pressed={showSettings}
            onClick={() => {
              setViewingSessionId(null);
              setHistoryOutputPath(null); setOutputReturn(null); setCenterTab("conversation");
              setSettingsTab("settings");
              setShowSettings((value) => !value);
            }}
          >
            <Icon name="gear" /> Settings<kbd className="sidebar__kbd">{shortcut(",")}</kbd>
          </button>
        </nav>
      </aside>

      <Splitter
        orientation="vertical"
        label="Resize the session list"
        onDelta={(delta) => setSidebarWidth(sidebarWidth + delta)}
      />

      <main className="workspace">
        <header className="toolbar" data-tauri-drag-region>
          <div className="toolbar__session" data-tauri-drag-region>
            {showSettings || compareIds ? null
              : viewingSessionId ? <><span className="toolbar__title">Saved session</span><span className="workspace__readonly">Read only</span></>
              : <>
                <SessionName config={phase.config} sessionId={session.sessionId} name={sessionName}
                  onSaved={(name) => { setSessionName(name); metaChanged(); }} />
                <TagEditor config={phase.config} sessionId={session.sessionId} tags={sessionTags}
                  onSaved={(tags) => { setSessionTags(tags); metaChanged(); }} />
                <NotesButton config={phase.config} sessionId={session.sessionId} notes={sessionNotes}
                  onSaved={(notes) => { setSessionNotes(notes); metaChanged(); }} />
              </>}
          </div>
          {showSettings ? (
            <nav className="segmented" role="group" aria-label="Settings views">
              <button type="button" aria-pressed={settingsTab === "settings"} onClick={() => setSettingsTab("settings")}>General</button>
              <button type="button" aria-pressed={settingsTab === "environment"} onClick={() => setSettingsTab("environment")}>Environment</button>
            </nav>
          ) : !viewingSessionId && !compareIds ? (
            <nav className="segmented" role="group" aria-label="Workspace views">
              <button
                type="button"
                aria-pressed={centerTab === "conversation"}
                title={`Conversation (${shortcut("1")})`}
                onClick={() => { setOutputReturn(null); setCenterTab("conversation"); }}
              >
                Conversation
              </button>
              <button
                type="button"
                aria-pressed={centerTab === "outputs"}
                title={`Files the runs wrote (${shortcut("2")})`}
                onClick={() => { setOutputReturn(null); setOutputPath(undefined); setCenterTab("outputs"); }}
              >
                Outputs
              </button>
              <button type="button" aria-pressed={centerTab === "activity"} title={`Each run's steps, results, description and log (${shortcut("3")})`} onClick={() => { setOutputReturn(null); setCenterTab("activity"); }}>Activity</button>
              <button
                type="button"
                aria-pressed={centerTab === "guide"}
                title={`What each NetZoo method does and needs (${shortcut("4")})`}
                onClick={() => { setOutputReturn(null); setCenterTab("guide"); }}
              >
                Guide
              </button>
            </nav>
          ) : null}
          {canExport ? <div className="menu">
            <button className="icon-btn" type="button" aria-label="Export session" aria-haspopup="menu" aria-expanded={exportOpen}
              title="Export this session as Markdown or PDF" onClick={() => setExportOpen((value) => !value)}>
              <Icon name="share" />
            </button>
            {exportOpen ? <>
              <div className="menu__backdrop" onClick={() => setExportOpen(false)} />
              <div className="menu__list" role="menu" aria-label="Export session" onKeyDown={(event) => { if (event.key === "Escape") setExportOpen(false); }}>
                <button type="button" role="menuitem" autoFocus onClick={() => void exportSession("md")}>Markdown file<span>Saved to Downloads</span></button>
                <button type="button" role="menuitem" onClick={() => void exportSession("pdf")}>PDF…<span>Print dialog · Save as PDF</span></button>
              </div>
            </> : null}
          </div> : null}
          <button
            className="icon-btn"
            type="button"
            aria-label="Show inspector"
            aria-pressed={inspectorVisible}
            title={`${inspectorVisible ? "Hide" : "Show"} the plan and run activity (${shortcut("\\")})`}
            onClick={() => setInspector(!inspectorVisible)}
          >
            <Icon name="sidebarRight" />
          </button>
        </header>
        {historyOutputPath || (centerTab === "outputs" && outputReturn) ? <div className="workspace__return">
          <button className="btn btn--quiet btn--small" type="button" onClick={() => {
            if (historyOutputPath) setHistoryOutputPath(null);
            else { setCenterTab(outputReturn!); setOutputReturn(null); }
          }}>{historyOutputPath ? "← Back to saved Activity" : outputReturn === "activity" ? "← Back to Activity" : "← Back to conversation"}</button>
          <span>Output preview · {historyOutputPath ?? outputPath}</span>
        </div> : null}
        <div className="workspace__content">
          {showSettings ? (
            settingsTab === "environment" ? <EnvironmentPane config={phase.config} />
              : <SettingsView config={phase.config} onClose={() => setShowSettings(false)} onExportDiagnostics={exportDiagnosticsFile} />
          ) : compareIds ? (
            <CompareView
              config={phase.config}
              sessionIds={compareIds}
              onClose={() => setCompareIds(null)}
              onOpenSession={openSession}
              onOpenOutput={(path) => { setCompareIds(null); openLiveOutput(path, "conversation"); }}
            />
          ) : viewingSessionId ? (
            <>
            <div className="workspace__page" hidden={historyOutputPath !== null}>
            <TranscriptView
              key={viewingSessionId}
              config={phase.config}
              sessionId={viewingSessionId}
              onOpenOutput={setHistoryOutputPath}
              onChanged={metaChanged}
              onClose={() => { setViewingSessionId(null); setHistoryOutputPath(null); }}
              onResume={(sessionId) => {
                setViewingSessionId(null);
                setCenterTab("conversation");
                socket.current?.close();
                void connect(sessionId);
              }}
            />
            </div>
            {historyOutputPath ? <FilesPane key={`history-${historyOutputPath}`} config={phase.config} initialPath={historyOutputPath} onOpenSession={openSession} /> : null}
            </>
          ) : centerTab === "outputs" ? (
            <FilesPane key={session.sessionId} config={phase.config} initialPath={outputPath} onOpenSession={openSession} refreshToken={session.busy} />
          ) : centerTab === "guide" ? (
            <NetZooPyGuide />
          ) : null}
          <div className="workspace__page" hidden={showSettings || !!viewingSessionId || !!compareIds || centerTab !== "activity"}>
            <Timeline key={`activity-${session.sessionId}`} trace={session.trace} entries={session.entries} sessionId={session.sessionId} busy={session.busy} incomplete={session.missedEvents} onOpenOutput={(path) => openLiveOutput(path, "activity")} />
          </div>
          <div className="workspace__page" hidden={showSettings || !!viewingSessionId || !!compareIds || centerTab !== "conversation"}>
            <Conversation
              key={session.sessionId}
              session={session}
              config={phase.config}
              onAnswer={(text) => socket.current?.answer(text)}
              onSlash={(command) => socket.current?.answer(command, false)}
              onApprove={(hash) => socket.current?.approveExecution(hash)}
              onDecline={() => socket.current?.declineExecution()}
              onCancel={() => socket.current?.cancel()}
              onOpenOutputs={(paths) => { if (paths[0]) openLiveOutput(paths[0], "conversation"); }}
              composerFooter={<ModelSwitch config={phase.config} model={session.models?.response ?? sessionModel} busy={session.busy}
                refusals={session.entries.filter((entry) => entry.kind === "error" && entry.errorType.startsWith("Model")).length}
                onSwitch={(model) => socket.current?.setModel(model)} />}
              findOpen={findOpen}
              onCloseFind={() => setFindOpen(false)}
              onRetry={(text, model) => model ? socket.current?.retryOn(model, text) : socket.current?.answer(text)}
            />
          </div>
        </div>
      </main>

      {inspectorVisible ? <Splitter
        orientation="vertical"
        label="Resize the inspector"
        onDelta={(delta) => setInspectorWidth(inspectorWidth - delta)}
      /> : null}

      <aside className="inspector" aria-label="Current session inspector" hidden={!inspectorVisible} style={{ width: inspectorWidth }}>
        {/* Without a plan the pane is one line, so the timeline gets the room. */}
        <div className={`inspector__slot${plan ? "" : " inspector__slot--empty"}`} style={plan ? { height: planHeight } : undefined}>
          <PlanPane plan={plan} hash={session.view?.plan_hash ?? null} />
        </div>
        {plan ? <Splitter
          orientation="horizontal"
          label="Resize the plan"
          onDelta={(delta) => setPlanHeight(planHeight + delta)}
        /> : null}
        <div className="inspector__slot inspector__slot--rest">
          <Timeline key={session.sessionId} trace={session.trace} entries={session.entries} sessionId={session.sessionId} busy={session.busy} incomplete={session.missedEvents} onExpand={() => { setViewingSessionId(null); setShowSettings(false); setHistoryOutputPath(null); setOutputReturn(null); setCenterTab("activity"); }} onOpenOutput={(path) => openLiveOutput(path, "conversation")} />
        </div>
      </aside>

      {newSessionOpen ? (
        <NewSessionDialog
          config={phase.config}
          onCancel={() => setNewSessionOpen(false)}
          onStart={(options) => {
            setNewSessionOpen(false);
            setViewingSessionId(null);
            setShowSettings(false);
            setCenterTab("conversation");
            socket.current?.close();
            void connect(undefined, options);
          }}
        />
      ) : null}

      {paletteOpen ? (
        <CommandPalette
          config={phase.config}
          commands={paletteCommands}
          currentId={session.sessionId}
          onOpenSession={openSession}
          onClose={() => setPaletteOpen(false)}
        />
      ) : null}

      <FileDrop onToast={setToast} onShowConversation={() => showView("conversation")} />
      {toast ? <div className="toast" role="status">{toast}<button type="button" aria-label="Dismiss" onClick={() => setToast(null)}>×</button></div> : null}

      {printText !== null ? createPortal(<article className="print-sheet"><Markdown>{printText}</Markdown></article>, document.body) : null}

      <StatusBar
        session={session}
        onNewSession={() => {
          setCenterTab("conversation");
          void connect();
        }}
      />
    </div>
  );
}

export type { DaemonConfig };
