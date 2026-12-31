//! The bundled server (the `thingprism-server` sidecar): started with the app, stopped with it.
//!
//! The server watches its standard input: when this process exits, even by crashing, the pipe closes and
//! the server shuts down by itself.
//!
//! It is started with `std::process`, not tauri-plugin-shell: that plugin injects a script into every page
//! that takes over `target="_blank"` links and opens them with its own `open` command, which the page is not
//! allowed to call, so those links did nothing.

use std::error::Error;
use std::ffi::OsString;
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager};

#[cfg(target_os = "linux")]
use crate::appimage;
use crate::line::{self, Line};
use crate::{port, settings};

/// A folder among the app's resources (`bundle.resources` in tauri.conf.json), and the program in it.
const FOLDER: &str = "server";
const PROGRAM: &str = "thingprism-server";
pub const STARTUP_TIMEOUT: Duration = Duration::from_secs(90);
/// The server gives its shutdown 15 seconds once its standard input closes, then exits regardless.
const STOP_TIMEOUT: Duration = Duration::from_secs(30);

/// The server ends with this code when it wants to be started again, to put a backup back before it opens
/// the database (`RESTART_EXIT_CODE` on its side).
const START_AGAIN: i32 = 86;
/// How this program writes down the end of the server.
const EXITED: &str = "server exited";
/// How much of the log the splash shows when the server does not start.
const LAST_LINES: usize = 6;
/// A server that asks for it twice in this time would do so for ever.
const TOO_SOON: Duration = Duration::from_secs(10);

/// Where the server runs, and the running process.
#[derive(Default)]
pub struct Server {
    place: OnceLock<Place>,
    running: Mutex<Option<Running>>,
}

pub struct Place {
    pub port: u16,
    pub data_dir: PathBuf,
    pub log_path: PathBuf,
}

struct Running {
    /// Dropping it closes the server's stdin, which asks it to shut down.
    stdin: ChildStdin,
    /// Set once the process has exited.
    exited: Arc<AtomicBool>,
}

/// Starts the server for the first time. Answers where it is, and a flag that is set when it exits.
pub fn start(app: &AppHandle) -> Result<(&Place, Arc<AtomicBool>), Box<dyn Error>> {
    let data_dir = match std::env::var_os("THINGPRISM_DATA_DIR") {
        Some(dir) => PathBuf::from(dir),
        None => app.path().app_data_dir()?,
    };
    std::fs::create_dir_all(&data_dir)?;
    settings::load(app, &data_dir);
    let log_dir = app.path().app_log_dir()?;
    std::fs::create_dir_all(&log_dir)?;
    let log_path = log_dir.join("server.log");

    let port = match std::env::var("THINGPRISM_DESKTOP_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
    {
        Some(port) => port,
        None => {
            let port = port::choose(settings::get(app).port)?;
            if let Err(error) = settings::change(app, |settings| settings.port = Some(port)) {
                eprintln!("the port is not kept: {error}");
            }
            port
        }
    };
    app.manage(Line::new(port)?);
    let place = app.state::<Server>().inner().place.get_or_init(|| Place {
        port,
        data_dir,
        log_path,
    });
    let exited = Arc::new(AtomicBool::new(false));
    spawn(app, place, File::create(&place.log_path)?, exited.clone(), false)?;
    Ok((place, exited))
}

/// What the server is told beyond its arguments.
fn environment(app: &AppHandle, place: &Place) -> Vec<(&'static str, OsString)> {
    vec![
        ("THINGPRISM_DATA_DIR", place.data_dir.clone().into()),
        (line::TOKEN_ENV, app.state::<Line>().token().into()),
    ]
}

/// Starts the sidecar. `exited` is set when it has ended and is not started again. `asked_for`: the server
/// before this one asked to be started again.
fn spawn(
    app: &AppHandle,
    place: &Place,
    log: File,
    exited: Arc<AtomicBool>,
    asked_for: bool,
) -> Result<(), Box<dyn Error>> {
    let mut command = Command::new(program(app)?);
    command
        .args([
            "all",
            "--host",
            "127.0.0.1",
            "--port",
            &place.port.to_string(),
            "--exit-on-stdin-close",
        ])
        .envs(environment(app, place))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(target_os = "linux")]
    if let Some(image) = appimage::image() {
        for (name, value) in image.environment(std::env::vars_os()) {
            match value {
                Some(value) => command.env(name, value),
                None => command.env_remove(name),
            };
        }
    }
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
    app.state::<Server>().running.lock().unwrap().replace(Running {
        stdin,
        exited: exited.clone(),
    });
    let app = app.clone();
    let begun = Instant::now();
    std::thread::spawn(move || {
        let (line, code) = match child.wait() {
            Ok(status) => (format!("{EXITED} ({status})"), status.code()),
            Err(error) => (format!("cannot wait for the server: {error}"), None),
        };
        record(&log, &line);
        // `stop` and `end` have taken the entry: then the server was meant to end.
        let wanted = app.state::<Server>().running.lock().unwrap().is_some();
        if wanted && starts_again(code, asked_for.then(|| begun.elapsed())) {
            eprintln!("[shell] server restarts");
            match start_again(&app, exited.clone()) {
                Ok(()) => return,
                Err(error) => record(&log, &format!("the server could not be started again: {error}")),
            }
        }
        eprintln!("[shell] server ended");
        exited.store(true, Ordering::SeqCst);
    });
    Ok(())
}

/// `lasted`: how long a server ran that was itself started again for this reason.
fn starts_again(code: Option<i32>, lasted: Option<Duration>) -> bool {
    code == Some(START_AGAIN) && lasted.is_none_or(|lasted| lasted > TOO_SOON)
}

fn start_again(app: &AppHandle, exited: Arc<AtomicBool>) -> Result<(), Box<dyn Error>> {
    let place = app
        .state::<Server>()
        .inner()
        .place
        .get()
        .ok_or("the server never started")?;
    let log = OpenOptions::new().append(true).open(&place.log_path)?;
    spawn(app, place, log, exited, true)
}

/// Where the bundled server is, with `.exe` on Windows.
fn program(app: &AppHandle) -> tauri::Result<PathBuf> {
    let name = format!("{PROGRAM}{}", std::env::consts::EXE_SUFFIX);
    let folder = app.path().resource_dir()?.join(FOLDER);
    #[cfg(target_os = "linux")]
    if let Some(image) = appimage::image() {
        let servers = app.path().app_local_data_dir()?.join("servers");
        return Ok(image.beside(&folder, &servers)?.join(name));
    }
    Ok(folder.join(name))
}

/// How the log ends: what the server said last, without what this program and the packaging say about its end.
pub fn last_words(log: &Path) -> String {
    let bytes = std::fs::read(log).unwrap_or_default();
    let text = String::from_utf8_lossy(&bytes);
    let lines: Vec<&str> = text
        .lines()
        .map(str::trim_end)
        .filter(|line| !line.is_empty() && !line.starts_with(EXITED) && !line.starts_with("[PYI-"))
        .collect();
    lines[lines.len().saturating_sub(LAST_LINES)..].join("\n")
}

/// Where our own pages come from, once the server was started.
pub fn address(app: &AppHandle) -> Option<String> {
    let place = app.state::<Server>().inner().place.get()?;
    Some(format!("http://127.0.0.1:{}", place.port))
}

pub fn log_path(app: &AppHandle) -> Option<PathBuf> {
    app.state::<Server>().place.get().map(|place| place.log_path.clone())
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

/// When the app exits: closes the server's standard input and does not wait for it.
pub fn end(app: &AppHandle) {
    app.state::<Server>().running.lock().unwrap().take();
}

/// Asks the server to shut down and waits until its process is gone, so that it no longer holds the
/// database, the data folder or its own program file. Used before installing an update.
pub fn stop(app: &AppHandle) -> Result<(), String> {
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
pub fn restart(app: &AppHandle) -> Result<(), String> {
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
    let exited = Arc::new(AtomicBool::new(false));
    spawn(app, place, log, exited.clone(), false).map_err(|error| error.to_string())?;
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

pub fn healthy(port: u16) -> bool {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_server_that_asks_for_it_is_started_again() {
        for code in [None, Some(0), Some(1), Some(3), Some(85)] {
            assert!(!starts_again(code, None), "{code:?}");
        }
        assert!(starts_again(Some(START_AGAIN), None));
        assert!(starts_again(Some(START_AGAIN), Some(Duration::from_secs(600))));
        assert!(!starts_again(Some(START_AGAIN), Some(Duration::from_secs(3))));
    }
}
