//! The shell: one window, one daemon container, one secret.
//!
//! The token is generated here and never written to disk or to `.env`. The
//! renderer receives it over IPC because it needs it for the WebSocket, but
//! nothing outside this process ever sees it, and a new one is minted every
//! launch.

mod docker;
mod window_state;

use std::sync::Mutex;

use serde::Serialize;
use tauri::{Manager, State};

const DEFAULT_PORT: u16 = 8765;

struct Daemon {
    token: String,
    port: u16,
    root: Mutex<Option<std::path::PathBuf>>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct DaemonConfig {
    token: String,
    port: u16,
    base_url: String,
    socket_url: String,
}

#[tauri::command]
fn daemon_config(daemon: State<'_, Daemon>) -> DaemonConfig {
    DaemonConfig {
        token: daemon.token.clone(),
        port: daemon.port,
        base_url: format!("http://127.0.0.1:{}", daemon.port),
        socket_url: format!("ws://127.0.0.1:{}", daemon.port),
    }
}

/// Async on purpose: Tauri runs a plain `fn` command on the main thread, so a
/// `docker compose up` that took a minute froze the whole window (the beach
/// ball people answered with Force Quit). The Docker work runs on a blocking
/// worker and the event loop keeps drawing.
#[tauri::command]
async fn start_daemon(daemon: State<'_, Daemon>) -> Result<(), docker::DaemonFault> {
    let token = daemon.token.clone();
    let port = daemon.port;
    let root = tauri::async_runtime::spawn_blocking(move || {
        let root = docker::project_root()?;
        docker::start(&root, &token, port)?;
        Ok::<_, docker::DaemonFault>(root)
    })
    .await
    .map_err(|error| docker::DaemonFault::internal(error.to_string()))??;
    *daemon.root.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(root);
    Ok(())
}

#[tauri::command]
fn stop_daemon(daemon: State<'_, Daemon>) {
    let root = daemon
        .root
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .clone();
    if let Some(root) = root {
        // Returns at once: the stop runs in a detached docker process.
        docker::stop(&root);
    }
}

#[tauri::command]
async fn check_environment() -> Result<Vec<docker::EnvironmentCheck>, String> {
    tauri::async_runtime::spawn_blocking(docker::environment_checks)
        .await
        .map_err(|error| error.to_string())
}

/// Open a web destination in the system browser, never in the privileged webview.
#[tauri::command]
fn open_external_url(url: String) -> Result<(), String> {
    if !(url.starts_with("https://") || url.starts_with("http://"))
        || url.chars().any(char::is_control)
    {
        return Err("Only HTTP and HTTPS links can be opened.".into());
    }
    #[cfg(target_os = "macos")]
    let result = std::process::Command::new("/usr/bin/open")
        .arg(&url)
        .status();
    #[cfg(target_os = "linux")]
    let result = std::process::Command::new("xdg-open").arg(&url).status();
    #[cfg(target_os = "windows")]
    let result = std::process::Command::new("rundll32.exe")
        .args(["url.dll,FileProtocolHandler", &url])
        .status();
    result
        .map_err(|error| error.to_string())
        .and_then(|status| {
            if status.success() {
                Ok(())
            } else {
                Err("The system browser could not open this link.".into())
            }
        })
}

/// The file a project-relative output path names, only when it lies inside the
/// project's `outputs/` folder (after symlinks are followed).
fn resolve_output(root: &std::path::Path, path: &str) -> Result<std::path::PathBuf, String> {
    let relative = std::path::Path::new(path);
    if path.is_empty() || relative.is_absolute() || path.chars().any(char::is_control) {
        return Err("Only files in the outputs folder can be opened.".into());
    }
    let outputs = root
        .join("outputs")
        .canonicalize()
        .map_err(|_| "The outputs folder could not be found.".to_string())?;
    let target = root
        .join(relative)
        .canonicalize()
        .map_err(|_| format!("This file no longer exists: {path}"))?;
    if !target.starts_with(&outputs) || !target.is_file() {
        return Err("Only files in the outputs folder can be opened.".into());
    }
    Ok(target)
}

/// Open a result file in the app the system uses for its type (Excel or
/// Numbers for .csv/.tsv, a text editor for .txt), or show it in Finder.
/// The in-window preview is capped and small; a real table reads better in a
/// spreadsheet. Paths arrive project-relative, like every path on the wire.
#[tauri::command]
fn open_output_file(daemon: State<'_, Daemon>, path: String, reveal: bool) -> Result<(), String> {
    let root = current_root(&daemon)?;
    let target = resolve_output(&root, &path)?;
    #[cfg(target_os = "macos")]
    let result = {
        let mut command = std::process::Command::new("/usr/bin/open");
        if reveal {
            command.arg("-R");
        }
        command.arg(&target).status().map(|status| status.success())
    };
    #[cfg(target_os = "linux")]
    let result = std::process::Command::new("xdg-open")
        .arg(if reveal { target.parent().unwrap_or(&target) } else { &target })
        .status()
        .map(|status| status.success());
    #[cfg(target_os = "windows")]
    let result = if reveal {
        // explorer.exe exits with 1 even when it opened the window.
        std::process::Command::new("explorer.exe")
            .arg(format!("/select,{}", target.display()))
            .status()
            .map(|_| true)
    } else {
        std::process::Command::new("rundll32.exe")
            .arg("url.dll,FileProtocolHandler")
            .arg(&target)
            .status()
            .map(|status| status.success())
    };
    result.map_err(|error| error.to_string()).and_then(|opened| {
        if opened {
            Ok(())
        } else if reveal {
            Err("The file could not be shown in Finder.".into())
        } else {
            Err("No app on this computer opens this kind of file. Use Show in Finder, then Open With.".into())
        }
    })
}

/// A file-name stem from a session name: letters, digits, `-` and `_` only.
fn export_stem(stem: Option<String>) -> String {
    let cleaned: String = stem
        .unwrap_or_default()
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '-' })
        .collect::<String>()
        .split('-')
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>()
        .join("-")
        .chars()
        .take(60)
        .collect();
    if cleaned.is_empty() { "netzoo-run".into() } else { cleaned }
}

/// Write a new file in the person's Downloads folder; never overwrites one.
fn write_download(contents: &str, stem: &str, format: &str) -> Result<std::path::PathBuf, String> {
    use std::io::Write;
    let home = std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .ok_or("Could not find your Downloads directory.")?;
    let directory = std::path::PathBuf::from(home).join("Downloads");
    if !directory.is_dir() {
        return Err("Your Downloads directory is unavailable. Use Copy matches instead.".into());
    }
    let short = uuid::Uuid::new_v4().simple().to_string();
    let path = directory.join(format!("{}-{}.{}", stem, &short[..8], format));
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)
        .map_err(|error| error.to_string())?;
    file.write_all(contents.as_bytes())
        .map_err(|error| error.to_string())?;
    Ok(path)
}

#[tauri::command]
fn export_run_log(contents: String, format: String, stem: Option<String>) -> Result<String, String> {
    if !matches!(format.as_str(), "txt" | "json" | "md") || contents.len() > 20_000_000 {
        return Err(
            "Exports must be text, JSON or Markdown and smaller than 20 MB. Filter the log before exporting."
                .into(),
        );
    }
    let path = write_download(&contents, &export_stem(stem), &format)?;
    Ok(format!("Saved to {}", path.display()))
}

/// The project folder the daemon container sees as /work.
fn current_root(daemon: &Daemon) -> Result<std::path::PathBuf, String> {
    match daemon
        .root
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .clone()
    {
        Some(root) => Ok(root),
        None => docker::project_root().map_err(|fault| format!("{} {}", fault.message, fault.remedy)),
    }
}

/// A path inside the project, as the project-relative, `/`-separated form the
/// agent reads ("data/x.csv"); None when it lies outside (after symlinks).
fn project_relative(root: &std::path::Path, path: &std::path::Path) -> Option<String> {
    let root = root.canonicalize().ok()?;
    let target = path.canonicalize().ok()?;
    let relative = target.strip_prefix(&root).ok()?;
    let parts: Vec<String> = relative
        .components()
        .map(|part| part.as_os_str().to_string_lossy().into_owned())
        .collect();
    if parts.is_empty() {
        return Some(".".into());
    }
    Some(parts.join("/"))
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct DroppedPath {
    path: String,
    name: String,
    /// Project-relative path, or None when NetZoo cannot see the file.
    relative: Option<String>,
    is_dir: bool,
    exists: bool,
}

/// Where files dragged onto the window sit relative to the project.
#[tauri::command]
fn locate_dropped(daemon: State<'_, Daemon>, paths: Vec<String>) -> Result<Vec<DroppedPath>, String> {
    let root = current_root(&daemon)?;
    Ok(paths
        .into_iter()
        .take(50)
        .map(|path| {
            let target = std::path::PathBuf::from(&path);
            DroppedPath {
                name: target
                    .file_name()
                    .map(|name| name.to_string_lossy().into_owned())
                    .unwrap_or_else(|| path.clone()),
                relative: project_relative(&root, &target),
                is_dir: target.is_dir(),
                exists: target.exists(),
                path,
            }
        })
        .collect())
}

/// Copies larger than this are refused: a mistaken drop of a whole disk
/// should not fill the project folder.
const IMPORT_LIMIT_BYTES: u64 = 10 * 1024 * 1024 * 1024;

fn tree_size(path: &std::path::Path, total: &mut u64) -> std::io::Result<()> {
    let meta = std::fs::symlink_metadata(path)?;
    if meta.file_type().is_symlink() {
        return Ok(());
    }
    if meta.is_dir() {
        for entry in std::fs::read_dir(path)? {
            tree_size(&entry?.path(), total)?;
            if *total > IMPORT_LIMIT_BYTES {
                return Ok(());
            }
        }
    } else {
        *total += meta.len();
    }
    Ok(())
}

fn copy_tree(from: &std::path::Path, to: &std::path::Path) -> std::io::Result<()> {
    let meta = std::fs::symlink_metadata(from)?;
    if meta.file_type().is_symlink() {
        return Ok(());
    }
    if meta.is_dir() {
        std::fs::create_dir(to)?;
        for entry in std::fs::read_dir(from)? {
            let entry = entry?;
            copy_tree(&entry.path(), &to.join(entry.file_name()))?;
        }
    } else {
        std::fs::copy(from, to)?;
    }
    Ok(())
}

/// A name in `dir` that is not taken yet: `x.csv`, then `x-2.csv`, `x-3.csv`...
fn free_name(dir: &std::path::Path, name: &str) -> std::path::PathBuf {
    let candidate = dir.join(name);
    if !candidate.exists() {
        return candidate;
    }
    let (stem, extension) = match name.rsplit_once('.') {
        Some((stem, extension)) if !stem.is_empty() => (stem.to_string(), format!(".{extension}")),
        _ => (name.to_string(), String::new()),
    };
    (2..)
        .map(|n| dir.join(format!("{stem}-{n}{extension}")))
        .find(|path| !path.exists())
        .expect("an unused name")
}

/// Copy a file or folder from outside the project into `data/imported/`, so
/// the agent (which sees only the project) can read it. The original is left
/// where it was. Only ever called after the person pressed "Copy into project".
#[tauri::command]
async fn import_into_project(daemon: State<'_, Daemon>, path: String) -> Result<String, String> {
    let root = current_root(&daemon)?;
    tauri::async_runtime::spawn_blocking(move || {
        let source = std::path::PathBuf::from(&path);
        if path.chars().any(char::is_control) || !source.is_absolute() || !source.exists() {
            return Err(format!("This file no longer exists: {path}"));
        }
        if let Some(relative) = project_relative(&root, &source) {
            return Ok(relative);
        }
        let mut total = 0;
        tree_size(&source, &mut total).map_err(|error| error.to_string())?;
        if total > IMPORT_LIMIT_BYTES {
            return Err("This is larger than 10 GB. Move it into the project's data folder in Finder or Explorer instead.".into());
        }
        let name = source
            .file_name()
            .map(|name| name.to_string_lossy().into_owned())
            .ok_or("This path has no file name.")?;
        let directory = root.join("data").join("imported");
        std::fs::create_dir_all(&directory).map_err(|error| error.to_string())?;
        let target = free_name(&directory, &name);
        if let Err(error) = copy_tree(&source, &target) {
            let _ = if target.is_dir() { std::fs::remove_dir_all(&target) } else { std::fs::remove_file(&target) };
            return Err(format!("Copy failed: {error}"));
        }
        project_relative(&root, &target).ok_or_else(|| "The copy is not inside the project.".into())
    })
    .await
    .map_err(|error| error.to_string())?
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct AppInfo {
    name: String,
    version: String,
    tauri_version: String,
    os: String,
    arch: String,
    project_root: Option<String>,
}

fn collect_app_info(app: &tauri::AppHandle, daemon: &Daemon) -> AppInfo {
    let package = app.package_info();
    AppInfo {
        name: package.name.clone(),
        version: package.version.to_string(),
        tauri_version: tauri::VERSION.to_string(),
        os: format!("{} {}", std::env::consts::OS, std::env::consts::FAMILY),
        arch: std::env::consts::ARCH.to_string(),
        project_root: current_root(daemon).ok().map(|root| root.display().to_string()),
    }
}

#[tauri::command]
fn app_info(app: tauri::AppHandle, daemon: State<'_, Daemon>) -> AppInfo {
    collect_app_info(&app, &daemon)
}

/// Blank out the session token and anything shaped like a provider key.
fn redact(text: &str, token: &str) -> String {
    let mut text = if token.is_empty() { text.to_string() } else { text.replace(token, "[token]") };
    for prefix in ["sk-or-", "sk-ant-", "sk-proj-", "sk-"] {
        let mut out = String::with_capacity(text.len());
        let mut rest = text.as_str();
        while let Some(index) = rest.find(prefix) {
            out.push_str(&rest[..index]);
            let tail = &rest[index..];
            let length = tail
                .find(|c: char| !(c.is_ascii_alphanumeric() || c == '-' || c == '_'))
                .unwrap_or(tail.len());
            if length >= prefix.len() + 16 {
                out.push_str("[key]");
            } else {
                out.push_str(&tail[..length]);
            }
            rest = &tail[length..];
        }
        out.push_str(rest);
        text = out;
    }
    text
        .lines()
        .map(|line| match line.find("API_KEY=") {
            Some(index) => format!("{}API_KEY=[key]", &line[..index]),
            None => line.to_string(),
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// One text file for someone helping with a problem: app and system versions,
/// the environment check, the daemon container's state and recent log, and
/// what the window reports about itself (never the conversation text).
#[tauri::command]
async fn export_diagnostics(
    app: tauri::AppHandle,
    daemon: State<'_, Daemon>,
    report: String,
) -> Result<String, String> {
    let info = collect_app_info(&app, &daemon);
    let token = daemon.token.clone();
    let root = current_root(&daemon).ok();
    let report: String = report.chars().take(200_000).collect();
    tauri::async_runtime::spawn_blocking(move || {
        let mut text = String::from("# NetZoo Agent diagnostics\n\n");
        text.push_str(&format!(
            "app: {} {}\ntauri: {}\nsystem: {} ({})\nproject: {}\n",
            info.name,
            info.version,
            info.tauri_version,
            info.os,
            info.arch,
            info.project_root.as_deref().unwrap_or("(not found)"),
        ));
        text.push_str("\n## Environment check\n\n");
        for check in docker::environment_checks() {
            text.push_str(&format!("- [{}] {}: {}", check.status, check.label, check.detail));
            if !check.remedy.is_empty() {
                text.push_str(&format!(" -> {}", check.remedy));
            }
            text.push('\n');
        }
        if let Some(root) = root {
            text.push_str(&docker::daemon_report(&root));
        }
        text.push_str("\n## Window\n\n");
        text.push_str(&report);
        text.push('\n');
        let path = write_download(&redact(&text, &token), "netzoo-diagnostics", "txt")?;
        Ok(path.display().to_string())
    })
    .await
    .map_err(|error| error.to_string())?
}

/// Tell the person a turn finished or needs them while the window is in the
/// background: a system notification, the Dock badge (macOS/Linux) and a
/// bounce or taskbar flash. Called only by the window, with its own text.
#[tauri::command]
fn notify_attention(app: tauri::AppHandle, window: tauri::WebviewWindow, title: String, body: String) {
    use tauri_plugin_notification::NotificationExt;
    let title: String = title.chars().take(120).collect();
    let body: String = body.chars().take(400).collect();
    let _ = app.notification().builder().title(title).body(body).show();
    #[cfg(not(target_os = "windows"))]
    let _ = window.set_badge_count(Some(1));
    let _ = window.request_user_attention(Some(tauri::UserAttentionType::Informational));
}

/// The person is back: clear the badge and stop any bounce or flash.
#[tauri::command]
fn clear_attention(window: tauri::WebviewWindow) {
    #[cfg(not(target_os = "windows"))]
    let _ = window.set_badge_count(None);
    let _ = window.request_user_attention(None);
}

/// The print dialog, where "Save as PDF" lives. WKWebView ignores
/// `window.print()`, so macOS goes through the webview; elsewhere the window
/// calls `window.print()` itself.
#[tauri::command]
fn print_page(window: tauri::WebviewWindow) -> Result<(), String> {
    window.print().map_err(|error| error.to_string())
}

fn mint_token() -> String {
    format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    )
}

fn configured_port() -> u16 {
    std::env::var("NETZOO_DAEMON_PORT")
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(DEFAULT_PORT)
}

fn shutdown_daemon(handle: &tauri::AppHandle) {
    let daemon = handle.state::<Daemon>();
    let root = daemon
        .root
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .clone();
    if let Some(root) = root {
        docker::stop(&root);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn external_links_reject_local_files_and_control_characters() {
        for url in [
            "file:///etc/passwd",
            "javascript:alert(1)",
            "https://example.com\n--arg",
        ] {
            assert!(open_external_url(url.into()).is_err());
        }
    }

    #[test]
    fn output_files_must_lie_inside_outputs() {
        let root = std::env::temp_dir().join(format!("netzoo-open-{}", uuid::Uuid::new_v4().simple()));
        std::fs::create_dir_all(root.join("outputs/run")).unwrap();
        std::fs::create_dir_all(root.join("data")).unwrap();
        std::fs::write(root.join("outputs/run/table.tsv"), "a\tb\n").unwrap();
        std::fs::write(root.join("data/secret.tsv"), "x\n").unwrap();
        assert_eq!(
            resolve_output(&root, "outputs/run/table.tsv").unwrap(),
            root.join("outputs/run/table.tsv").canonicalize().unwrap()
        );
        for path in [
            "",
            "data/secret.tsv",
            "outputs/../data/secret.tsv",
            "outputs/run",
            "outputs/run/missing.tsv",
            "/etc/passwd",
            "outputs/run/table.tsv\n",
        ] {
            assert!(resolve_output(&root, path).is_err(), "{path:?} should be refused");
        }
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(root.join("data/secret.tsv"), root.join("outputs/link.tsv")).unwrap();
            assert!(resolve_output(&root, "outputs/link.tsv").is_err());
        }
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn log_exports_reject_other_formats_and_oversized_content() {
        assert!(export_run_log("test".into(), "sh".into(), None).is_err());
        assert!(export_run_log("x".repeat(20_000_001), "txt".into(), None).is_err());
    }

    #[test]
    fn diagnostics_hide_the_token_and_keys() {
        // The fake key is assembled at run time so the publish scan does not take it for a real one.
        let key = format!("sk-or-v1-{}", "0123456789abcdef0123");
        let text = format!("token abc123token here\nkey {key} end\nOPENROUTER_API_KEY=secret\nsk-short stays");
        let out = redact(&text, "abc123token");
        assert!(!out.contains("abc123token"));
        assert!(!out.contains("0123456789abcdef"));
        assert!(!out.contains("secret"));
        assert!(out.contains("[token]") && out.contains("[key]"));
        assert!(out.contains("sk-short stays"));
    }

    #[test]
    fn dropped_paths_inside_the_project_become_relative() {
        let root = std::env::temp_dir().join(format!("netzoo-drop-{}", uuid::Uuid::new_v4().simple()));
        std::fs::create_dir_all(root.join("data/sub")).unwrap();
        std::fs::write(root.join("data/sub/x.csv"), "a").unwrap();
        let outside = std::env::temp_dir().join(format!("netzoo-out-{}.csv", uuid::Uuid::new_v4().simple()));
        std::fs::write(&outside, "b").unwrap();
        assert_eq!(project_relative(&root, &root.join("data/sub/x.csv")).as_deref(), Some("data/sub/x.csv"));
        assert_eq!(project_relative(&root, &root.join("data/../data/sub")).as_deref(), Some("data/sub"));
        assert_eq!(project_relative(&root, &outside), None);
        // A free name never overwrites.
        std::fs::write(root.join("data/x.csv"), "c").unwrap();
        assert_eq!(free_name(&root.join("data"), "x.csv"), root.join("data/x-2.csv"));
        assert_eq!(free_name(&root.join("data"), "new"), root.join("data/new"));
        let _ = std::fs::remove_dir_all(&root);
        let _ = std::fs::remove_file(&outside);
    }

    #[test]
    fn export_names_keep_only_safe_characters() {
        assert_eq!(export_stem(None), "netzoo-run");
        assert_eq!(export_stem(Some("../PCA on 40 tumours!".into())), "PCA-on-40-tumours");
        assert_eq!(export_stem(Some("肺癌".into())), "netzoo-run");
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .manage(window_state::Tracked::default())
        .manage(Daemon {
            token: mint_token(),
            port: configured_port(),
            root: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![
            daemon_config,
            start_daemon,
            stop_daemon,
            check_environment,
            open_external_url,
            open_output_file,
            export_run_log,
            notify_attention,
            clear_attention,
            print_page,
            locate_dropped,
            import_into_project,
            app_info,
            export_diagnostics
        ])
        .setup(|app| {
            // Without an application menu, macOS never delivers Cmd-C/V/X or
            // Cmd-A to the webview, so the task box cannot be pasted into.
            // Pasting a file path is the ordinary way to answer this agent.
            // Windows and Linux need no menu for that, and there the default
            // one would add a File/Edit/View bar across the top of the window.
            #[cfg(target_os = "macos")]
            app.set_menu(tauri::menu::Menu::default(app.handle())?)?;
            // The window starts hidden (tauri.conf.json) so it appears once,
            // already at its saved place, instead of jumping there.
            if let Some(window) = app.get_webview_window("main") {
                window_state::restore(&window);
                let _ = window.show();
            }
            Ok(())
        })
        .on_window_event(|window, event| match event {
            tauri::WindowEvent::Moved(_) | tauri::WindowEvent::Resized(_) => window_state::track(window),
            tauri::WindowEvent::CloseRequested { .. } => window_state::save(window.app_handle()),
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("failed to start the NetZoo Agent window")
        .run(|handle, event| {
            // The container has to be stopped from the event loop, not from a
            // window event: quitting the app on macOS (Cmd-Q, the Dock, an
            // Apple Event) tears the process down without ever emitting
            // WindowEvent::Destroyed, which left the daemon running.
            if matches!(event, tauri::RunEvent::Exit) {
                window_state::save(handle);
                shutdown_daemon(handle);
            }
        });
}
