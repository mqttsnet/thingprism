//! From the start of the program to the first page: the server is started, a splash page is shown until it
//! answers, then the web UI is loaded from it.

use std::error::Error;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager, Url, WebviewWindow};

use crate::{autostart, grants, links, server, settings, tray, update, views, window};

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
    let hidden = in_tray && autostart::started_hidden();
    if hidden {
        window::leave_dock(app);
    }
    autostart::refresh(app);
    let window = window::create(app, place.port, !hidden)?;
    links::setup(app);
    let (port, data_dir, log_path) = (place.port, place.data_dir.clone(), place.log_path.clone());
    std::thread::spawn(move || open_when_ready(window, port, &data_dir, &log_path, &exited));
    Ok(())
}

fn open_when_ready(window: WebviewWindow, port: u16, data_dir: &Path, log_path: &Path, exited: &AtomicBool) {
    let started = Instant::now();
    while !server::healthy(port) {
        if exited.load(Ordering::SeqCst) || started.elapsed() > server::STARTUP_TIMEOUT {
            let log = serde_json::to_string(&log_path.display().to_string()).unwrap_or_default();
            let _ = window.eval(format!(
                "window.thingprismStartupFailed && window.thingprismStartupFailed({log})"
            ));
            return;
        }
        std::thread::sleep(Duration::from_millis(200));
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
    let first = links::take_waiting(&app).unwrap_or_else(|| "/".to_owned());
    let url = serde_json::to_string(entry_url(port, data_dir, &first).as_str()).unwrap_or_default();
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

/// On first run, open setup with the one-time token so the owner never has to look for the file.
fn entry_url(port: u16, data_dir: &Path, first: &str) -> Url {
    let token = std::fs::read_to_string(data_dir.join("setup-token"))
        .map(|token| token.trim().to_string())
        .unwrap_or_default();
    let url = if token.is_empty() {
        format!("http://127.0.0.1:{port}{first}")
    } else {
        format!("http://127.0.0.1:{port}/setup#setup_token={token}")
    };
    Url::parse(&url).expect("loopback URL is valid")
}
