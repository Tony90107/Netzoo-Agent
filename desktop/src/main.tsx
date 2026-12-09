import React from "react";
import ReactDOM from "react-dom/client";

import { App } from "./app/App";
import { ErrorBoundary } from "./app/ErrorBoundary";
import "./styles.css";

// The desktop shell draws its own title bar (Overlay style): the window
// buttons sit over the sidebar, so the page leaves room for them.
if ("__TAURI_INTERNALS__" in window && /Mac/.test(navigator.platform)) {
  document.documentElement.dataset.shell = "mac";
}

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
);
