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
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager};

/// Next to the app's own program (`bundle.externalBin` in tauri.conf.json).
const SIDECAR: &str = "thingprism-server";
pub const STARTUP_TIMEOUT: Duration = Duration::from_secs(90);
/// The server gives its shutdown 15 seconds once its standard input closes, then exits regardless.
const STOP_TIMEOUT: Duration = Duration::from_secs(30);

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
    let place = app.state::<Server>().inner().place.get_or_init(|| Place {
        port,
        data_dir,
        log_path,
    });
    let exited = spawn(app, place, File::create(&place.log_path)?)?;
    Ok((place, exited))
}

/// What the server is told beyond its arguments.
fn environment(place: &Place) -> Vec<(&'static str, OsString)> {
    vec![("THINGPRISM_DATA_DIR", place.data_dir.clone().into())]
}

/// Starts the sidecar and returns the flag that is set when it exits.
fn spawn(app: &AppHandle, place: &Place, log: File) -> Result<Arc<AtomicBool>, Box<dyn Error>> {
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
        .envs(environment(place))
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
    let exited = spawn(app, place, log).map_err(|error| error.to_string())?;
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

fn free_port() -> std::io::Result<u16> {
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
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
