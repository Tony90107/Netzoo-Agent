//! The window opens where it was last closed, at the size it had.
//!
//! The geometry is tracked from move/resize events and written once on exit:
//! quitting on macOS (Cmd-Q, the Dock) never sends the window a close event,
//! and by `RunEvent::Exit` the window may already be gone, so it cannot be
//! asked then. A saved place that no longer lies on any screen (a monitor was
//! unplugged) is ignored and the window opens centred at its default size.

use std::path::PathBuf;
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, Runtime, Window};

const FILE: &str = "window-state.json";
/// How much of the window must land on a screen for the saved place to count.
const VISIBLE_MIN: i64 = 120;

#[derive(Serialize, Deserialize, Clone, Copy, Debug, PartialEq)]
pub struct Geometry {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
    #[serde(default)]
    pub maximized: bool,
}

#[derive(Default)]
pub struct Tracked(pub Mutex<Option<Geometry>>);

fn path<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join(FILE))
}

/// True when at least a `VISIBLE_MIN`-square corner of the window overlaps one of the screens.
pub fn on_some_screen(geometry: &Geometry, screens: &[(i32, i32, u32, u32)]) -> bool {
    let (left, top) = (geometry.x as i64, geometry.y as i64);
    let (right, bottom) = (left + geometry.width as i64, top + geometry.height as i64);
    screens.iter().any(|&(x, y, width, height)| {
        let (sx, sy) = (x as i64, y as i64);
        let overlap_w = right.min(sx + width as i64) - left.max(sx);
        let overlap_h = bottom.min(sy + height as i64) - top.max(sy);
        overlap_w >= VISIBLE_MIN && overlap_h >= VISIBLE_MIN
    })
}

/// Put the window back where it was. Any failure leaves the configured default.
pub fn restore<R: Runtime>(window: &tauri::WebviewWindow<R>) {
    let app = window.app_handle();
    let Some(saved) = path(app)
        .and_then(|file| std::fs::read_to_string(file).ok())
        .and_then(|text| serde_json::from_str::<Geometry>(&text).ok())
    else {
        return;
    };
    if saved.width < 200 || saved.height < 200 {
        return;
    }
    let screens: Vec<_> = window
        .available_monitors()
        .unwrap_or_default()
        .iter()
        .map(|monitor| {
            let area = monitor.work_area();
            (area.position.x, area.position.y, area.size.width, area.size.height)
        })
        .collect();
    if !on_some_screen(&saved, &screens) {
        return;
    }
    let _ = window.set_size(PhysicalSize::new(saved.width, saved.height));
    let _ = window.set_position(PhysicalPosition::new(saved.x, saved.y));
    if saved.maximized {
        let _ = window.maximize();
    }
    if let Some(tracked) = app.try_state::<Tracked>() {
        *tracked.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(saved);
    }
}

/// Remember the window's place after it moved or resized. While it is
/// maximized, full screen or minimized only that flag changes, so leaving
/// those states returns to the last ordinary size.
pub fn track<R: Runtime>(window: &Window<R>) {
    let Some(tracked) = window.app_handle().try_state::<Tracked>() else { return };
    let mut slot = tracked.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    if window.is_minimized().unwrap_or(false) || window.is_fullscreen().unwrap_or(false) {
        return;
    }
    let maximized = window.is_maximized().unwrap_or(false);
    if maximized {
        if let Some(geometry) = slot.as_mut() {
            geometry.maximized = true;
        }
        return;
    }
    if let (Ok(position), Ok(size)) = (window.outer_position(), window.inner_size()) {
        *slot = Some(Geometry {
            x: position.x,
            y: position.y,
            width: size.width,
            height: size.height,
            maximized: false,
        });
    }
}

pub fn save<R: Runtime>(app: &AppHandle<R>) {
    let Some(tracked) = app.try_state::<Tracked>() else { return };
    let Some(geometry) = *tracked.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) else {
        return;
    };
    let Some(file) = path(app) else { return };
    if let Some(dir) = file.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    if let Ok(text) = serde_json::to_string(&geometry) {
        let _ = std::fs::write(file, text);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: (i32, i32, u32, u32) = (0, 0, 2880, 1800);

    fn at(x: i32, y: i32) -> Geometry {
        Geometry { x, y, width: 1320, height: 860, maximized: false }
    }

    #[test]
    fn a_place_on_a_screen_is_kept() {
        assert!(on_some_screen(&at(100, 100), &[SCREEN]));
        // Mostly off to the right, but a usable corner is still on screen.
        assert!(on_some_screen(&at(2600, 100), &[SCREEN]));
    }

    #[test]
    fn a_place_on_an_unplugged_screen_is_dropped() {
        assert!(!on_some_screen(&at(-3000, 100), &[SCREEN]));
        assert!(!on_some_screen(&at(2850, 100), &[SCREEN]));
        assert!(!on_some_screen(&at(100, 100), &[]));
        // A second screen to the left makes the same place valid.
        assert!(on_some_screen(&at(-3000, 100), &[SCREEN, (-3840, 0, 3840, 2160)]));
    }
}
