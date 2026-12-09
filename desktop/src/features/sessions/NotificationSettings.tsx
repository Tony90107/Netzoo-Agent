import { useState } from "react";

import { notificationsEnabled, setNotificationsEnabled } from "../../app/useAttention";

/** Background-run alerts: on by default, kept per device. */
export function NotificationSettings() {
  const [on, setOn] = useState(notificationsEnabled);
  return <div className="set__group">
    <h2 className="set__title">Notifications</h2>
    <label className="set__check">
      <input type="checkbox" checked={on} onChange={(event) => { setOn(event.target.checked); setNotificationsEnabled(event.target.checked); }} />
      Alert me when a turn finishes or needs my answer while NetZoo is in the background
    </label>
    <p className="set__note">A system notification, plus a badge on the Dock icon (macOS) or a flashing taskbar button (Windows). Nothing is shown while you are looking at the window.</p>
  </div>;
}
