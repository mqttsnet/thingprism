//! From the start of the program to the first page: the server is started, a splash page is shown until it
//! answers, then the web UI is loaded from it.

use std::error::Error;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Deserialize;
use tauri::{AppHandle, Manager, Url, WebviewWindow};

use crate::line::{Line, Trouble};
use crate::{autostart, grants, links, lock, server, settings, texts, tray, update, views, window};

pub fn begin(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let (place, exited) = server::start(app)?;
    settings::load(app, &place.data_dir);
    let in_tray = match tray::setup(app, autostart::started_hidden()) {
        Ok(()) => true,
        Err(error) => {
            // Some Linux desktops have none: then the app ends with its window.
            eprintln!("there is no tray: {error}");
            false
        }
    };
    #[cfg(target_os = "macos")]
    menu_setup(app);
    let hidden = in_tray && autostart::started_hidden();
    if hidden {
        window::leave_dock(app);
    }
    autostart::refresh(app);
    lock::watch(app);
    let window = window::create(app, place.port, !hidden)?;
    links::setup(app);
    let (port, data_dir, log_path) = (place.port, place.data_dir.clone(), place.log_path.clone());
    std::thread::spawn(move || open_when_ready(window, port, &data_dir, &log_path, &exited));
    Ok(())
}

fn open_when_ready(window: WebviewWindow, port: u16, data_dir: &Path, log_path: &Path, exited: &AtomicBool) {
    let started = Instant::now();
    while !server::healthy(port) {
        let ended = exited.load(Ordering::SeqCst);
        if ended || started.elapsed() > server::STARTUP_TIMEOUT {
            let reason = server::last_words(log_path);
            eprintln!("[shell] server failed: {reason}; log {}", log_path.display());
            let told = serde_json::json!({ "ended": ended, "reason": reason });
            // A server that ends at once is faster than the splash.
            for _ in 0..200 {
                if window::has_splash(window.app_handle()) {
                    break;
                }
                std::thread::sleep(Duration::from_millis(50));
            }
            let _ = window.eval(format!(
                "window.thingprismStartupFailed && window.thingprismStartupFailed({told})"
            ));
            window::show(window.app_handle());
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let app = window.app_handle().clone();
    let version = app.package_info().version.to_string();
    eprintln!("ThingPrism is ready at http://127.0.0.1:{port}/ (version {version})");
    grants::allow_web_ui(&app, port);
    // Replace the splash in the history rather than navigating past it. Otherwise Back, which
    // WebKit also binds to the Backspace key outside text fields, returns to a splash that never
    // moves on again.
    // From here on a link goes to the page itself; one that came earlier is where it starts.
    window::page_is_there(&app);
    let first = first_page(&app, port, data_dir, links::take_waiting(&app));
    let url = serde_json::Value::from(first.as_str());
    if let Err(error) = window.eval(format!("window.location.replace({url})")) {
        eprintln!("cannot open the web UI: {error}");
    }
    views::tidy(&app);
    match std::env::var(update::UPDATED_FROM_ENV) {
        Ok(from) => update::note(&app, format!("updated from {from} to {version}")),
        Err(_) if std::env::args().any(|arg| arg == update::CLI_FLAG) => update::from_command_line(app),
        Err(_) => {}
    }
}

/// A link of the splash was clicked, after a start that failed.
pub fn chosen(app: &AppHandle, what: &str) {
    match what {
        "again" => app.request_restart(),
        "log" => {
            if let Some(log) = server::log_path(app) {
                if let Err(error) = open::that_detached(&log) {
                    eprintln!("cannot open {}: {error}", log.display());
                }
            }
        }
        "quit" => app.exit(1),
        _ => {}
    }
}

#[cfg(target_os = "macos")]
fn menu_setup(app: &AppHandle) {
    crate::menu::set(app);
    app.on_menu_event(|app, event| {
        crate::menu::chosen(app, event.id().as_ref());
    });
}

/// The page has nobody signed in, after a backup was put back or when a session has ended. Answers whether the
/// window is on its way in; not twice within ten seconds, or a page that is refused all the same would go round
/// for ever.
#[tauri::command(async)]
pub fn window_let_in(app: AppHandle, next: String) -> bool {
    static LAST: Mutex<Option<Instant>> = Mutex::new(None);
    {
        let mut last = LAST.lock().unwrap();
        if last.is_some_and(|last| last.elapsed() < Duration::from_secs(10)) {
            return false;
        }
        *last = Some(Instant::now());
    }
    let (Some(window), Some(entered)) = (window::main(&app), enter(&app).unwrap_or_default()) else {
        return false;
    };
    let path = serde_json::Value::from(entered.leading_to(&next));
    window.eval(format!("window.location.replace({path})")).is_ok()
}

#[derive(Deserialize)]
struct Entered {
    code: String,
    new: bool,
}

impl Entered {
    /// The server sends the window on to `next`, and only to a page of its own.
    fn leading_to(&self, next: &str) -> String {
        format!("/api/shell/enter?code={}&next={}", self.code, links::encoded(next))
    }
}

/// None: somebody has to sign in.
fn enter(app: &AppHandle) -> Result<Option<Entered>, Trouble> {
    let who = serde_json::json!({ "display_name": texts::name_of_the_user() });
    app.state::<Line>().ask("/enter", &who)
}

/// Where the window goes first. On somebody's own computer the server lets them in without asking for anything
/// (`modules/workspace/shell_api.py`); with several people, or where the owner wants to be asked, the page asks.
fn first_page(app: &AppHandle, port: u16, data_dir: &Path, waiting: Option<String>) -> Url {
    let path = match enter(app) {
        Ok(Some(entered)) => {
            let next = waiting.unwrap_or_else(|| if entered.new { "/welcome" } else { "/" }.to_owned());
            entered.leading_to(&next)
        }
        Ok(None) => waiting.unwrap_or_else(|| "/".to_owned()),
        Err(trouble) => {
            eprintln!("the server does not let the app in by itself: {trouble}");
            with_setup_token(data_dir, waiting)
        }
    };
    Url::parse(&format!("http://127.0.0.1:{port}{path}")).expect("a path on this computer is a valid address")
}

/// For a server that knows no other way in: setup is opened with the one-time token, so that nobody has to look
/// for the file.
fn with_setup_token(data_dir: &Path, waiting: Option<String>) -> String {
    match std::fs::read_to_string(data_dir.join("setup-token")) {
        Ok(token) if !token.trim().is_empty() => format!("/setup#setup_token={}", token.trim()),
        _ => waiting.unwrap_or_else(|| "/".to_owned()),
    }
}
