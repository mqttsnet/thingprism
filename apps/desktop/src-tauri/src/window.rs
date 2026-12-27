//! The main window: made, brought to the front, and what a browser would do for its page.
//!
//! Links that open a new tab go to the system browser (`mailto:` to the mail app), and downloads are saved
//! to the Downloads folder. A web view on its own drops both.

use std::collections::HashMap;
use std::error::Error;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{AppHandle, Manager, Url, WebviewWindow, WebviewWindowBuilder};

pub fn main(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

/// Brings the main window to the front, wherever it was: behind others, in the Dock or taskbar, hidden.
pub fn show(app: &AppHandle) {
    if let Some(window) = main(app) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// The main window of tauri.conf.json (`"create": false` there), made here so that it gets the
/// handlers a browser would otherwise provide.
///
/// - A link with `target="_blank"` or `window.open` asks for a new window, which a web view refuses
///   by default, so the click did nothing. Web addresses and `mailto:` open in the system's default
///   app instead, and the app's own pages open in this window.
/// - A `mailto:` link in the page is handed to the mail app; the web view cannot show it.
/// - Downloads (exports, the diagnostics bundle, recovery codes): WebKit cancels them when nobody
///   handles them. They go to the Downloads folder under the name the server gave (` (1)` and so on
///   when it is taken), and the page is told where, see `downloaded`.
pub fn create(app: &AppHandle, port: u16) -> Result<WebviewWindow, Box<dyn Error>> {
    let config = app
        .config()
        .app
        .windows
        .iter()
        .find(|window| window.label == "main")
        .ok_or("main window is missing from tauri.conf.json")?
        .clone();
    let own = format!("http://127.0.0.1:{port}");
    let for_new_windows = app.clone();
    // Where each download is going, by URL: macOS reports no path when one finishes.
    let destinations: Mutex<HashMap<String, Vec<PathBuf>>> = Mutex::default();
    let window = WebviewWindowBuilder::from_config(app, &config)?
        .on_new_window(move |url, _features| {
            if url.origin().ascii_serialization() == own {
                if let Some(window) = main(&for_new_windows) {
                    let _ = window.navigate(url);
                }
            } else {
                open_outside(&url);
            }
            NewWindowResponse::Deny
        })
        .on_navigation(|url| {
            if matches!(url.scheme(), "mailto" | "tel") {
                open_outside(url);
                return false;
            }
            true
        })
        .on_download(move |webview, event| {
            match event {
                DownloadEvent::Requested { url, destination } => {
                    let mut map = destinations.lock().unwrap();
                    map.entry(url.to_string()).or_default().push(destination.clone());
                }
                DownloadEvent::Finished { url, path, success } => {
                    let started = destinations
                        .lock()
                        .unwrap()
                        .get_mut(url.as_str())
                        .and_then(|paths| (!paths.is_empty()).then(|| paths.remove(0)));
                    downloaded(&webview, path.or(started).as_deref(), success);
                }
                _ => {}
            }
            true
        })
        .build()?;
    Ok(window)
}

/// Opens a web address or `mailto:` link in the system's default app. Nothing else (no files, no
/// other schemes) leaves the web view this way.
pub fn open_outside(url: &Url) {
    if !matches!(url.scheme(), "http" | "https" | "mailto" | "tel") {
        eprintln!(
            "not opening {}: only web, mail and phone links open outside the app",
            url.scheme()
        );
        return;
    }
    if let Err(error) = open::that_detached(url.as_str()) {
        eprintln!("cannot open {url}: {error}");
    }
}

/// Tells the page that a download ended, as a `thingprism:download` event with `{ ok, name, path }`.
/// The page shows it (apps/web/src/shared/native/downloads.ts); a browser would show its own bar.
pub fn downloaded(webview: &tauri::Webview, path: Option<&Path>, success: bool) {
    let detail = serde_json::json!({
        "ok": success,
        "name": path.and_then(Path::file_name).map(|name| name.to_string_lossy().into_owned()),
        "path": path.map(|path| path.display().to_string()),
    });
    let script = format!("window.dispatchEvent(new CustomEvent('thingprism:download', {{ detail: {detail} }}))");
    if let Err(error) = webview.eval(script) {
        eprintln!("cannot tell the page about a download: {error}");
    }
}
