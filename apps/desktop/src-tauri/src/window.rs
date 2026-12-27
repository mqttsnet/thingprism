//! The main window: made, brought to the front, and what a browser would do for its page.
//!
//! Links that open a new tab go to the system browser (`mailto:` to the mail app), and downloads are saved
//! to the Downloads folder. A web view on its own drops both.

use std::error::Error;
use std::sync::atomic::{AtomicBool, Ordering};

use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, Url, WebviewWindow, WebviewWindowBuilder, WindowEvent};

use crate::downloads::Downloads;
use crate::{tray, views};

pub fn main(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

/// Brings the main window to the front, wherever it was: behind others, in the Dock or taskbar, hidden.
pub fn show(app: &AppHandle) {
    #[cfg(target_os = "macos")]
    let _ = app.set_activation_policy(tauri::ActivationPolicy::Regular);
    if let Some(window) = main(app) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

/// The page has something to answer or to read, after a click in the tray for example.
#[tauri::command]
pub fn window_show(app: AppHandle) {
    show(&app);
}

/// Whether the web UI is in the window, and no longer the splash.
#[derive(Default)]
pub struct Page(AtomicBool);

pub fn page_is_there(app: &AppHandle) {
    app.state::<Page>().0.store(true, Ordering::SeqCst);
}

pub fn has_page(app: &AppHandle) -> bool {
    app.state::<Page>().0.load(Ordering::SeqCst)
}

/// Opens a page of the web UI by its path. The page does it by itself when it can, so that nothing that is
/// open or typed in gets lost; before somebody has signed in, it is loaded.
pub fn open_page(app: &AppHandle, path: &str) {
    let (Some(window), true) = (main(app), path.starts_with('/') && !path.starts_with("//")) else {
        return;
    };
    let path = serde_json::Value::from(path);
    let script = format!(
        "if (window.dispatchEvent(new CustomEvent('thingprism:open', {{ detail: {{ path: {path} }}, cancelable: true }}))) \
         window.location.assign({path})"
    );
    if let Err(error) = window.eval(script) {
        eprintln!("cannot open {path}: {error}");
    }
}

/// Hides the main window without ending what it does: its page stays alive and keeps the tray right.
pub fn hide(app: &AppHandle) {
    if let Some(window) = main(app) {
        let _ = window.hide();
    }
    leave_dock(app);
}

/// An app without a window has no place in the Dock and the program switcher (macOS).
pub fn leave_dock(app: &AppHandle) {
    #[cfg(target_os = "macos")]
    let _ = app.set_activation_policy(tauri::ActivationPolicy::Accessory);
    #[cfg(not(target_os = "macos"))]
    let _ = app;
}

/// Tells the page something, as a `thingprism:<what>` event. Nothing of it is a secret, and a page that is
/// not there yet misses it.
pub fn tell_page(app: &AppHandle, what: &str, detail: &serde_json::Value) {
    let Some(window) = main(app) else { return };
    if let Err(error) = window.eval(event_script(what, detail)) {
        eprintln!("cannot tell the page about {what}: {error}");
    }
}

/// JSON is a part of JavaScript, except for two line separators in old engines, which are escaped.
fn event_script(what: &str, detail: &serde_json::Value) -> String {
    let detail = detail
        .to_string()
        .replace('\u{2028}', "\\u2028")
        .replace('\u{2029}', "\\u2029");
    format!("window.dispatchEvent(new CustomEvent('thingprism:{what}', {{ detail: {detail} }}))")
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
///   when it is taken), and the page is told where, see `downloads`.
///
/// `visible`: not when the system started the app at sign-in; then it waits in the tray.
pub fn create(app: &AppHandle, port: u16, visible: bool) -> Result<WebviewWindow, Box<dyn Error>> {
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
    let window = WebviewWindowBuilder::from_config(app, &config)?
        .visible(visible)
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
        .on_page_load(|_, payload| {
            if matches!(payload.event(), PageLoadEvent::Started) {
                views::hide_all();
            }
        })
        .on_download(|webview, event| {
            let downloads = webview.state::<Downloads>();
            match event {
                DownloadEvent::Requested { url, destination } => downloads.started(url.as_str(), destination),
                DownloadEvent::Finished { url, path, success } => {
                    downloads.finished(webview.app_handle(), url.as_str(), path, success);
                }
                _ => {}
            }
            true
        })
        .build()?;
    let closing = app.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            tray::closing(&closing, api);
        }
    });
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
