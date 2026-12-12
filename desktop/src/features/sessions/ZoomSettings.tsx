import { inShell, setZoom, stepZoom, useZoom, ZOOM_STEPS, zoomPercent } from "../../app/zoom";
import { shortcut } from "../../app/platform";

/** Display size for the desktop window; a browser tab uses the browser's own zoom. */
export function ZoomSettings() {
  const level = useZoom();
  if (!inShell()) return null;
  return <div className="set__group zoom-settings">
    <h2 className="set__title">Display size</h2>
    <div className="zoom-settings__row">
      <button className="btn btn--small" type="button" aria-label="Zoom out" disabled={level <= ZOOM_STEPS[0]} onClick={() => setZoom(stepZoom(level, -1))}>−</button>
      <select aria-label="Zoom level" value={String(level)} onChange={(event) => setZoom(Number(event.target.value))}>
        {ZOOM_STEPS.map((step) => <option key={step} value={String(step)}>{zoomPercent(step)}</option>)}
      </select>
      <button className="btn btn--small" type="button" aria-label="Zoom in" disabled={level >= ZOOM_STEPS[ZOOM_STEPS.length - 1]} onClick={() => setZoom(stepZoom(level, 1))}>+</button>
      <button className="btn btn--quiet btn--small" type="button" disabled={level === 1} onClick={() => setZoom(1)}>Actual size</button>
    </div>
    <p className="set__note">Scales text, buttons and figures together. Shortcuts: {shortcut("+")} larger, {shortcut("−")} smaller, {shortcut("0")} actual size. Kept on this device.</p>
  </div>;
}
