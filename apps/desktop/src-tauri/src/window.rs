//! The main window: made, brought to the front, and what a browser would do for its page.
//!
//! Links that open a new tab go to the system browser (`mailto:` to the mail app), and downloads are saved
//! to the Downloads folder. A web view on its own drops both.

use std::error::Error;
use std::sync::atomic::{AtomicBool, Ordering};

use tauri::plugin::TauriPlugin;
use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::window::Color;
use tauri::{AppHandle, Manager, Theme, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_window_state::{AppHandleExt, StateFlags};

use crate::downloads::Downloads;
use crate::{board, settings, startup, texts, tray, views};

pub const MAIN: &str = "main";

pub fn main(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window(MAIN)
}

const KEPT: StateFlags = StateFlags::SIZE
    .union(StateFlags::POSITION)
    .union(StateFlags::MAXIMIZED)
    .union(StateFlags::FULLSCREEN);

/// Size and place of the main window are kept for the next start; a screen that is gone does not count. Whether
/// it was visible is not: the app may have ended from the tray.
pub fn place_plugin() -> TauriPlugin<Wry> {
    tauri_plugin_window_state::Builder::new()
        .with_filter(|label| label == "main")
        .with_state_flags(KEPT)
        .build()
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

/// What is in the window: first the splash, then the web UI.
#[derive(Default)]
pub struct Page {
    splash: AtomicBool,
    web_ui: AtomicBool,
}

pub fn page_is_there(app: &AppHandle) {
    app.state::<Page>().web_ui.store(true, Ordering::SeqCst);
}

pub fn has_page(app: &AppHandle) -> bool {
    app.state::<Page>().web_ui.load(Ordering::SeqCst)
}

/// Whether the splash can be told something.
pub fn has_splash(app: &AppHandle) -> bool {
    app.state::<Page>().splash.load(Ordering::SeqCst)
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
    // Not only at the end: from here on the app may run for days, and end with the computer.
    if let Err(error) = app.save_window_state(KEPT) {
        eprintln!("the place of the window is not kept: {error}");
    }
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
    if let Some(window) = main(app) {
        tell(&window, what, detail);
    }
}

/// The same for the page of another window of ours.
pub fn tell(window: &WebviewWindow, what: &str, detail: &serde_json::Value) {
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
/// Files that are dropped go to the page (`dragDropEnabled` is off): Tauri would keep every drop for itself.
///
/// `visible`: not when the system started the app at sign-in; then it waits in the tray.
pub fn create(app: &AppHandle, port: u16, visible: bool) -> Result<WebviewWindow, Box<dyn Error>> {
    let mut config = app
        .config()
        .app
        .windows
        .iter()
        .find(|window| window.label == "main")
        .ok_or("main window is missing from tauri.conf.json")?
        .clone();
    config.url = WebviewUrl::App(format!("index.html?lang={}", texts::language(app)).into());
    let own = format!("http://127.0.0.1:{port}");
    let (for_new_windows, for_links) = (app.clone(), app.clone());
    let shown = AtomicBool::new(!visible);
    let window = WebviewWindowBuilder::from_config(app, &config)?
        // Shown once there is something to see, or it would flash white first.
        .visible(false)
        .theme(theme_of(settings::get(app).dark))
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
        .on_navigation(move |url| {
            if url.scheme() == SPLASH_LINKS {
                // Only the splash has these links; the pages do everything else through commands.
                if !has_page(&for_links) {
                    startup::chosen(&for_links, url.path());
                }
                return false;
            }
            if matches!(url.scheme(), "mailto" | "tel") {
                open_outside(url);
                return false;
            }
            if url.scheme() == "file" {
                return false; // a file that was dropped beside its place
            }
            true
        })
        .on_page_load(move |window, payload| match payload.event() {
            PageLoadEvent::Started => {
                views::hide_all();
                board::page_left(window.app_handle());
            }
            PageLoadEvent::Finished => {
                #[cfg(target_os = "macos")]
                crate::awake::keep(&window);
                window.state::<Page>().splash.store(true, Ordering::SeqCst);
                if !shown.swap(true, Ordering::SeqCst) {
                    let _ = window.show();
                    let _ = window.set_focus();
                    eprintln!("[shell] window visible");
                }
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
    paint(&window);
    let closing = app.clone();
    window.on_window_event(move |event| {
        if let WindowEvent::CloseRequested { api, .. } = event {
            tray::closing(&closing, api);
        }
    });
    Ok(window)
}

/// `thingprism-shell:again`, `log` and `quit`: links of the splash when the server does not start.
const SPLASH_LINKS: &str = "thingprism-shell";

/// The colours of the splash and of the page before it is there (splash.css, `page` in the web's theme.ts).
const LIGHT: Color = Color(246, 246, 246, 255);
const DARK: Color = Color(23, 28, 35, 255);

const fn theme_of(dark: Option<bool>) -> Option<Theme> {
    match dark {
        Some(true) => Some(Theme::Dark),
        Some(false) => Some(Theme::Light),
        None => None,
    }
}

/// What shows where the page has not drawn yet, also while the window is made larger.
fn paint(window: &WebviewWindow) {
    let dark = matches!(window.theme(), Ok(Theme::Dark));
    let _ = window.set_background_color(Some(if dark { DARK } else { LIGHT }));
}

/// The interface is dark or light by choice, or follows the system (null). The title bar goes along, and the
/// next start begins in the right colour.
#[tauri::command]
pub fn window_look(app: AppHandle, dark: Option<bool>) -> Result<(), String> {
    if let Some(window) = main(&app) {
        window.set_theme(theme_of(dark)).map_err(|error| error.to_string())?;
        paint(&window);
    }
    settings::change(&app, |settings| settings.dark = dark)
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
