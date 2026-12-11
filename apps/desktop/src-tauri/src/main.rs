//! ThingPrism desktop shell.
//!
//! Starts the bundled server (the `thingprism-server` sidecar) on a free loopback port with its data in
//! the OS app-data directory, shows a splash page until the server answers, then loads the web UI from
//! it. The server watches its standard input: when this process exits, even by crashing, the pipe
//! closes and the server shuts down by itself.
//!
//! The web UI gets exactly the system features it needs and nothing else: system notifications (the
//! notification plugin replaces the page's `window.Notification`) and the Dock/taskbar badge. See
//! `allow_web_ui`.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::File;
use std::io::{Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use tauri::ipc::CapabilityBuilder;
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewWindow};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

const SIDECAR: &str = "thingprism-server";
const STARTUP_TIMEOUT: Duration = Duration::from_secs(90);

/// Holds the sidecar. Dropping the handle closes the server's stdin, which asks it to shut down.
struct Server(Mutex<Option<CommandChild>>);

fn main() {
    let app = tauri::Builder::default()
        // Two instances would mean two servers on one database: focus the running one instead.
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_notification::init())
        .manage(Server(Mutex::new(None)))
        .setup(|app| {
            start_server(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to start ThingPrism");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            app.state::<Server>().0.lock().unwrap().take();
        }
    });
}

fn start_server(app: &AppHandle) -> Result<(), Box<dyn std::error::Error>> {
    let data_dir = match std::env::var_os("THINGPRISM_DATA_DIR") {
        Some(dir) => PathBuf::from(dir),
        None => app.path().app_data_dir()?,
    };
    std::fs::create_dir_all(&data_dir)?;
    let log_dir = app.path().app_log_dir()?;
    std::fs::create_dir_all(&log_dir)?;
    let log_path = log_dir.join("server.log");
    let mut log = File::create(&log_path)?;

    let port = match std::env::var("THINGPRISM_DESKTOP_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
    {
        Some(port) => port,
        None => free_port()?,
    };

    let (mut events, child) = app
        .shell()
        .sidecar(SIDECAR)?
        .args([
            "all",
            "--host",
            "127.0.0.1",
            "--port",
            &port.to_string(),
            "--exit-on-stdin-close",
        ])
        .env("THINGPRISM_DATA_DIR", &data_dir)
        .spawn()?;
    app.state::<Server>().0.lock().unwrap().replace(child);

    let exited = Arc::new(AtomicBool::new(false));
    let exited_flag = exited.clone();
    tauri::async_runtime::spawn(async move {
        while let Some(event) = events.recv().await {
            let line = match event {
                CommandEvent::Stdout(bytes) | CommandEvent::Stderr(bytes) => {
                    String::from_utf8_lossy(&bytes).trim_end().to_string()
                }
                CommandEvent::Error(message) => format!("sidecar error: {message}"),
                CommandEvent::Terminated(status) => {
                    exited_flag.store(true, Ordering::SeqCst);
                    format!("server exited (code {:?}, signal {:?})", status.code, status.signal)
                }
                _ => continue,
            };
            eprintln!("[server] {line}");
            let _ = writeln!(log, "{line}");
        }
    });

    let window = app.get_webview_window("main").ok_or("main window is missing")?;
    std::thread::spawn(move || open_when_ready(window, port, &data_dir, &log_path, &exited));
    Ok(())
}

fn open_when_ready(window: WebviewWindow, port: u16, data_dir: &Path, log_path: &Path, exited: &AtomicBool) {
    let started = Instant::now();
    while !healthy(port) {
        if exited.load(Ordering::SeqCst) || started.elapsed() > STARTUP_TIMEOUT {
            let log = serde_json::to_string(&log_path.display().to_string()).unwrap_or_default();
            let _ = window.eval(format!(
                "window.thingprismStartupFailed && window.thingprismStartupFailed({log})"
            ));
            return;
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    eprintln!("ThingPrism is ready at http://127.0.0.1:{port}/");
    if let Err(error) = allow_web_ui(window.app_handle(), port) {
        // Notifications are a convenience: without them the app still works.
        eprintln!("system notifications are unavailable: {error}");
    }
    // Replace the splash in the history rather than navigating past it. Otherwise Back, which
    // WebKit also binds to the Backspace key outside text fields, returns to a splash that never
    // moves on again.
    let url = serde_json::to_string(entry_url(port, data_dir).as_str()).unwrap_or_default();
    if let Err(error) = window.eval(format!("window.location.replace({url})")) {
        eprintln!("cannot open the web UI: {error}");
    }
}

/// Lets the web UI served by the sidecar, in the main window and on this port only, post system
/// notifications and set the badge. Pages get no other Tauri permission, and other origins none.
fn allow_web_ui(app: &AppHandle, port: u16) -> tauri::Result<()> {
    app.add_capability(
        CapabilityBuilder::new("web-ui")
            .remote(format!("http://127.0.0.1:{port}/*"))
            .local(false)
            .window("main")
            .permission("notification:allow-notify")
            .permission("notification:allow-is-permission-granted")
            .permission("notification:allow-request-permission")
            .permission("core:window:allow-set-badge-count"),
    )
}

/// On first run, open setup with the one-time token so the owner never has to look for the file.
fn entry_url(port: u16, data_dir: &Path) -> Url {
    let token = std::fs::read_to_string(data_dir.join("setup-token"))
        .map(|token| token.trim().to_string())
        .unwrap_or_default();
    let url = if token.is_empty() {
        format!("http://127.0.0.1:{port}/")
    } else {
        format!("http://127.0.0.1:{port}/setup#setup_token={token}")
    };
    Url::parse(&url).expect("loopback URL is valid")
}

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
}

fn healthy(port: u16) -> bool {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let Ok(mut stream) = TcpStream::connect_timeout(&address, Duration::from_millis(500)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(2)));
    let request = format!("GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut response = String::new();
    let _ = stream.read_to_string(&mut response);
    response.starts_with("HTTP/1.1 200") && response.contains("\"status\":\"ok\"")
}
