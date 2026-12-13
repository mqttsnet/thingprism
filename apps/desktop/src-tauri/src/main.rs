//! ThingPrism desktop shell.
//!
//! Starts the bundled server (the `thingprism-server` sidecar) on a free loopback port with its data in
//! the OS app-data directory, shows a splash page until the server answers, then loads the web UI from
//! it. The server watches its standard input: when this process exits, even by crashing, the pipe
//! closes and the server shuts down by itself.
//!
//! The web UI gets exactly the system features it needs and nothing else: system notifications (the
//! notification plugin replaces the page's `window.Notification`), the Dock/taskbar badge, and the
//! in-app update commands of `update.rs`. See `allow_web_ui`.
//!
//! What a browser does by itself, the shell does for the page (`main_window`): links that open a new
//! tab go to the system browser (`mailto:` to the mail app), and downloads are saved to the Downloads
//! folder. A web view on its own drops both.
//!
//! The server is started with `std::process`, not tauri-plugin-shell: that plugin injects a script
//! into every page that takes over `target="_blank"` links and opens them with its own `open`
//! command, which the page is not allowed to call, so those links did nothing.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod update;

use std::collections::HashMap;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use tauri::ipc::CapabilityBuilder;
use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{AppHandle, Manager, RunEvent, Url, WebviewWindow, WebviewWindowBuilder};

/// The bundled server, next to the app's own program (`bundle.externalBin` in tauri.conf.json).
const SIDECAR: &str = "thingprism-server";
const STARTUP_TIMEOUT: Duration = Duration::from_secs(90);
/// The server gives its shutdown 15 seconds once its standard input closes, then exits regardless.
const STOP_TIMEOUT: Duration = Duration::from_secs(30);

/// The bundled server: where it runs, and the running process.
#[derive(Default)]
struct Server {
    place: OnceLock<Place>,
    running: Mutex<Option<Running>>,
}

struct Place {
    port: u16,
    data_dir: PathBuf,
    log_path: PathBuf,
}

struct Running {
    /// Dropping it closes the server's stdin, which asks it to shut down.
    stdin: ChildStdin,
    /// Set once the process has exited.
    exited: Arc<AtomicBool>,
}

fn main() {
    let app = tauri::Builder::default()
        // Two instances would mean two servers on one database: focus the running one instead, and
        // pass it `--update` when that was asked for.
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.show();
                let _ = window.set_focus();
            }
            if argv.iter().any(|arg| arg == update::CLI_FLAG) {
                update::from_command_line(app.clone());
            }
        }))
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(Server::default())
        .manage(update::Updates::default())
        .invoke_handler(tauri::generate_handler![
            update::update_state,
            update::update_check,
            update::update_download,
            update::update_install,
        ])
        .setup(|app| {
            start_server(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to start ThingPrism");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            app.state::<Server>().running.lock().unwrap().take();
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

    let port = match std::env::var("THINGPRISM_DESKTOP_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
    {
        Some(port) => port,
        None => free_port()?,
    };
    let server = app.state::<Server>();
    let place = server.place.get_or_init(|| Place {
        port,
        data_dir,
        log_path,
    });
    let exited = spawn_server(app, place, File::create(&place.log_path)?)?;

    let window = main_window(app, port)?;
    let (data_dir, log_path) = (place.data_dir.clone(), place.log_path.clone());
    std::thread::spawn(move || open_when_ready(window, port, &data_dir, &log_path, &exited));
    Ok(())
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
fn main_window(app: &AppHandle, port: u16) -> Result<WebviewWindow, Box<dyn std::error::Error>> {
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
                if let Some(window) = for_new_windows.get_webview_window("main") {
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
fn open_outside(url: &Url) {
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
fn downloaded(webview: &tauri::Webview, path: Option<&Path>, success: bool) {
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

/// Starts the sidecar and returns the flag that is set when it exits.
fn spawn_server(app: &AppHandle, place: &Place, log: File) -> Result<Arc<AtomicBool>, Box<dyn std::error::Error>> {
    let mut command = Command::new(sidecar_path()?);
    command
        .args([
            "all",
            "--host",
            "127.0.0.1",
            "--port",
            &place.port.to_string(),
            "--exit-on-stdin-close",
        ])
        .env("THINGPRISM_DATA_DIR", &place.data_dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // The server is a console program: without this it would open a console window.
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command.spawn()?;
    let stdin = child.stdin.take().ok_or("the server has no standard input")?;

    let log = Arc::new(Mutex::new(log));
    if let Some(stdout) = child.stdout.take() {
        copy_lines(stdout, log.clone());
    }
    if let Some(stderr) = child.stderr.take() {
        copy_lines(stderr, log.clone());
    }
    let exited = Arc::new(AtomicBool::new(false));
    let exited_flag = exited.clone();
    std::thread::spawn(move || {
        let line = match child.wait() {
            Ok(status) => format!("server exited ({status})"),
            Err(error) => format!("cannot wait for the server: {error}"),
        };
        exited_flag.store(true, Ordering::SeqCst);
        record(&log, &line);
    });

    app.state::<Server>().running.lock().unwrap().replace(Running {
        stdin,
        exited: exited.clone(),
    });
    Ok(exited)
}

/// Where the bundled server is: next to this program, with `.exe` on Windows.
fn sidecar_path() -> std::io::Result<PathBuf> {
    let exe = tauri::utils::platform::current_exe()?;
    let dir = exe
        .parent()
        .ok_or_else(|| std::io::Error::other("the app's program has no folder"))?;
    Ok(dir.join(format!("{SIDECAR}{}", std::env::consts::EXE_SUFFIX)))
}

/// Copies what the server writes, line by line, to the log (and to this program's stderr).
fn copy_lines(stream: impl Read + Send + 'static, log: Arc<Mutex<File>>) {
    std::thread::spawn(move || {
        for line in BufReader::new(stream).split(b'\n').map_while(Result::ok) {
            record(&log, String::from_utf8_lossy(&line).trim_end());
        }
    });
}

fn record(log: &Mutex<File>, line: &str) {
    eprintln!("[server] {line}");
    let _ = writeln!(log.lock().unwrap(), "{line}");
}

/// Asks the server to shut down and waits until its process is gone, so that it no longer holds the
/// database, the data folder or its own program file. Used before installing an update.
pub(crate) fn stop_server(app: &AppHandle) -> Result<(), String> {
    let Some(Running { stdin, exited }) = app.state::<Server>().running.lock().unwrap().take() else {
        return Ok(());
    };
    // Closing its standard input is the shutdown signal (`--exit-on-stdin-close`).
    drop(stdin);
    let started = Instant::now();
    while !exited.load(Ordering::SeqCst) {
        if started.elapsed() > STOP_TIMEOUT {
            return Err(format!(
                "the server was still running {} s after it was asked to stop",
                STOP_TIMEOUT.as_secs()
            ));
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    Ok(())
}

/// Starts the server again on the same port, after an update could not be installed. The page that
/// is open reconnects by itself.
pub(crate) fn restart_server(app: &AppHandle) -> Result<(), String> {
    let place = app
        .state::<Server>()
        .inner()
        .place
        .get()
        .ok_or("the server never started")?;
    let log = OpenOptions::new()
        .append(true)
        .open(&place.log_path)
        .map_err(|error| error.to_string())?;
    let exited = spawn_server(app, place, log).map_err(|error| error.to_string())?;
    let started = Instant::now();
    while !healthy(place.port) {
        if exited.load(Ordering::SeqCst) || started.elapsed() > STARTUP_TIMEOUT {
            return Err(format!(
                "the server did not start again; see {}",
                place.log_path.display()
            ));
        }
        std::thread::sleep(Duration::from_millis(200));
    }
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
    let app = window.app_handle().clone();
    let version = app.package_info().version.to_string();
    eprintln!("ThingPrism is ready at http://127.0.0.1:{port}/ (version {version})");
    allow_web_ui(&app, port);
    // Replace the splash in the history rather than navigating past it. Otherwise Back, which
    // WebKit also binds to the Backspace key outside text fields, returns to a splash that never
    // moves on again.
    let url = serde_json::to_string(entry_url(port, data_dir).as_str()).unwrap_or_default();
    if let Err(error) = window.eval(format!("window.location.replace({url})")) {
        eprintln!("cannot open the web UI: {error}");
    }
    match std::env::var(update::UPDATED_FROM_ENV) {
        Ok(from) => update::note(&app, format!("updated from {from} to {version}")),
        Err(_) if std::env::args().any(|arg| arg == update::CLI_FLAG) => update::from_command_line(app),
        Err(_) => {}
    }
}

/// Lets the web UI served by the sidecar, in the main window and on this port only, post system
/// notifications, set the badge and use the in-app update commands. Pages get no other Tauri
/// permission, and other origins none. Each is a capability of its own, so one that cannot be added
/// does not take the other with it.
fn allow_web_ui(app: &AppHandle, port: u16) {
    let web_ui = |name: &str| {
        CapabilityBuilder::new(name)
            .remote(format!("http://127.0.0.1:{port}/*"))
            .local(false)
            .window("main")
    };
    let notifications = web_ui("web-ui")
        .permission("notification:allow-notify")
        .permission("notification:allow-is-permission-granted")
        .permission("notification:allow-request-permission")
        .permission("core:window:allow-set-badge-count");
    if let Err(error) = app.add_capability(notifications) {
        // Notifications are a convenience: without them the app still works.
        eprintln!("system notifications are unavailable: {error}");
    }
    let updates = web_ui("web-ui-updates")
        .permission("allow-update-state")
        .permission("allow-update-check")
        .permission("allow-update-download")
        .permission("allow-update-install");
    if let Err(error) = app.add_capability(updates) {
        // Without it the page offers the installers instead of updating in place.
        eprintln!("in-app updates are unavailable: {error}");
    }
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
