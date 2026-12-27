//! In-app updates (tauri-plugin-updater): download the new release for this installation, check
//! its signature, stop the bundled server, install over the current app and start the new version.
//!
//! Every release carries `latest.json` and one manifest per installer next to the installers, and
//! each update package is signed with the project's update key; `tauri.conf.json` holds the public
//! key and the manifest addresses (docs/release-maintenance.md, 「桌面安装与更新」). The web UI drives
//! the steps through four commands, which only the main window gets, and only on the bundled
//! server's origin (`allow_web_ui` in grants.rs):
//!
//! - `update_state`: what this copy is, and how far an update has got
//! - `update_check`: look for a new release
//! - `update_download`: download it in the background and check its signature
//! - `update_install`: stop the bundled server, install, start the new version
//!
//! The state lives here rather than in the page, so a download carries on while the dialog is
//! closed. `--update` on the command line, or sent to the running app by opening it with that flag,
//! runs the same steps without asking.

use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use tauri::utils::config::BundleType;
use tauri::{AppHandle, Manager};
use tauri_plugin_updater::{Error as UpdaterError, Update, UpdaterExt};

/// Install the latest release without asking, then start it.
pub const CLI_FLAG: &str = "--update";
/// Set for the new version's process, to the version it replaced.
pub const UPDATED_FROM_ENV: &str = "THINGPRISM_UPDATED_FROM";
const CHECK_TIMEOUT: Duration = Duration::from_secs(30);
const DOWNLOAD_ATTEMPTS: u32 = 3;

#[derive(Clone, Copy, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Phase {
    #[default]
    Idle,
    Checking,
    UpToDate,
    /// An update was found and is not downloaded yet.
    Available,
    Downloading,
    /// Downloaded and verified: it can be installed.
    Ready,
    Installing,
}

impl Phase {
    fn busy(self) -> bool {
        matches!(self, Phase::Checking | Phase::Downloading | Phase::Installing)
    }
}

/// The step that failed, so a report says where: looking for the update, downloading it, checking
/// its signature, stopping the server, installing, or starting the server again.
#[derive(Clone, Copy, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Stage {
    Check,
    Download,
    Verify,
    Stop,
    Install,
    Restart,
}

#[derive(Clone, Serialize)]
pub struct Failure {
    stage: Stage,
    message: String,
}

impl Failure {
    fn new(stage: Stage, message: impl ToString) -> Self {
        Self {
            stage,
            message: message.to_string(),
        }
    }
}

/// What the web UI reads.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Snapshot {
    /// Why this copy cannot update itself, or null when it can: `unsigned` (built without the
    /// update key), `package-manager` (deb, rpm), `read-only` (macOS: opened from the disk image
    /// or a quarantined download, not from Applications), `not-installed` (no installer bundle).
    unsupported: Option<&'static str>,
    /// How this copy was installed: `app`, `nsis`, `msi`, `appimage`, `deb`, `rpm`, or null.
    installer: Option<&'static str>,
    current_version: String,
    phase: Phase,
    /// The version found by the last check, when it is an update.
    version: Option<String>,
    downloaded: u64,
    total: Option<u64>,
    /// The last failure; cleared when a step starts again.
    error: Option<Failure>,
}

#[derive(Default)]
pub struct Updates(Mutex<Progress>);

#[derive(Default)]
struct Progress {
    phase: Phase,
    update: Option<Update>,
    bytes: Option<Vec<u8>>,
    downloaded: u64,
    total: Option<u64>,
    error: Option<Failure>,
}

fn progress(app: &AppHandle) -> MutexGuard<'_, Progress> {
    app.state::<Updates>()
        .inner()
        .0
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn snapshot(app: &AppHandle) -> Snapshot {
    let p = progress(app);
    Snapshot {
        unsupported: unsupported(app),
        installer: installer(),
        current_version: app.package_info().version.to_string(),
        phase: p.phase,
        version: p.update.as_ref().map(|update| update.version.clone()),
        downloaded: p.downloaded,
        total: p.total,
        error: p.error.clone(),
    }
}

fn installer() -> Option<&'static str> {
    Some(match tauri::utils::platform::bundle_type()? {
        BundleType::App | BundleType::Dmg => "app",
        BundleType::Nsis => "nsis",
        BundleType::Msi => "msi",
        BundleType::AppImage => "appimage",
        BundleType::Deb => "deb",
        BundleType::Rpm => "rpm",
        BundleType::Pacman => "pacman",
    })
}

/// Why this copy cannot install updates by itself, if it cannot.
fn unsupported(app: &AppHandle) -> Option<&'static str> {
    let pubkey = app
        .config()
        .plugins
        .0
        .get("updater")
        .and_then(|updater| updater.get("pubkey"))
        .and_then(|pubkey| pubkey.as_str())
        .unwrap_or_default();
    if pubkey.trim().is_empty() {
        return Some("unsigned");
    }
    match installer() {
        // Installed by the package manager, which also updates it.
        Some("deb" | "rpm" | "pacman") => Some("package-manager"),
        Some("appimage") if running_appimage(app) => None,
        Some("app") => macos_location(),
        Some("nsis" | "msi") => None,
        _ => Some("not-installed"),
    }
}

/// The updater replaces the AppImage the app was started from ($APPIMAGE).
#[cfg(target_os = "linux")]
fn running_appimage(app: &AppHandle) -> bool {
    app.env().appimage.is_some()
}

#[cfg(not(target_os = "linux"))]
fn running_appimage(_app: &AppHandle) -> bool {
    false
}

/// The app must run from a ThingPrism.app the updater can replace: not from the mounted disk image,
/// and not from the read-only copy macOS runs a quarantined download from (App Translocation).
fn macos_location() -> Option<&'static str> {
    let exe = std::env::current_exe().ok()?;
    let bundle = exe.parent()?.parent()?.parent()?;
    if bundle.extension().is_none_or(|ext| ext != "app") {
        return Some("not-installed");
    }
    let path = bundle.to_string_lossy();
    if path.starts_with("/Volumes/") || path.contains("/AppTranslocation/") {
        return Some("read-only");
    }
    None
}

#[tauri::command]
pub fn update_state(app: AppHandle) -> Snapshot {
    snapshot(&app)
}

#[tauri::command]
pub async fn update_check(app: AppHandle) -> Snapshot {
    check(&app).await;
    snapshot(&app)
}

#[tauri::command]
pub fn update_download(app: AppHandle) -> Snapshot {
    if let Some(update) = begin_download(&app) {
        let app = app.clone();
        tauri::async_runtime::spawn(async move { download(&app, update).await });
    }
    snapshot(&app)
}

/// On success the app restarts and the call never answers. On failure the server runs again and the
/// snapshot says what went wrong.
#[tauri::command]
pub async fn update_install(app: AppHandle) -> Snapshot {
    install(&app).await;
    snapshot(&app)
}

/// `--update`: the same steps as the dialog, without asking.
pub fn from_command_line(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        if let Some(reason) = unsupported(&app) {
            note(
                &app,
                format!("this copy cannot update itself ({reason}); use the installer from the release page"),
            );
            return;
        }
        let Some(update) = check(&app).await else {
            if progress(&app).phase == Phase::UpToDate {
                note(&app, format!("{} is the latest version", app.package_info().version));
            }
            return;
        };
        if begin_download(&app).is_some() {
            download(&app, update).await;
        }
        install(&app).await;
    });
}

async fn check(app: &AppHandle) -> Option<Update> {
    if unsupported(app).is_some() {
        return None;
    }
    {
        let mut p = progress(app);
        if p.phase.busy() {
            return None;
        }
        p.phase = Phase::Checking;
        p.error = None;
    }
    let result = match app.updater_builder().timeout(CHECK_TIMEOUT).build() {
        Ok(updater) => updater.check().await,
        Err(error) => Err(error),
    };
    let mut p = progress(app);
    match result {
        Ok(Some(update)) => {
            // A finished download of the same version is kept.
            let same = p.update.as_ref().is_some_and(|known| known.version == update.version);
            if !same {
                p.bytes = None;
                p.downloaded = 0;
                p.total = None;
            }
            p.phase = if p.bytes.is_some() {
                Phase::Ready
            } else {
                Phase::Available
            };
            p.update = Some(update.clone());
            drop(p);
            note(
                app,
                format!("{} is available (this is {})", update.version, update.current_version),
            );
            Some(update)
        }
        Ok(None) => {
            p.phase = Phase::UpToDate;
            p.update = None;
            p.bytes = None;
            None
        }
        Err(error) => {
            p.phase = Phase::Idle;
            p.error = Some(Failure::new(Stage::Check, &error));
            drop(p);
            note(app, format!("checking for updates failed: {error}"));
            None
        }
    }
}

fn begin_download(app: &AppHandle) -> Option<Update> {
    let mut p = progress(app);
    if p.phase != Phase::Available {
        return None;
    }
    p.phase = Phase::Downloading;
    p.error = None;
    p.downloaded = 0;
    p.total = None;
    p.update.clone()
}

async fn download(app: &AppHandle, update: Update) {
    note(
        app,
        format!("downloading {} from {}", update.version, update.download_url),
    );
    let mut attempt = 1;
    let result = loop {
        progress(app).downloaded = 0;
        let result = update
            .download(
                |chunk, total| {
                    let mut p = progress(app);
                    p.downloaded += chunk as u64;
                    p.total = total;
                },
                || {},
            )
            .await;
        match result {
            Err(UpdaterError::Reqwest(_) | UpdaterError::Network(_)) if attempt < DOWNLOAD_ATTEMPTS => {
                note(app, format!("download attempt {attempt} failed, trying again"));
                tokio::time::sleep(Duration::from_secs(2 * u64::from(attempt))).await;
                attempt += 1;
            }
            other => break other,
        }
    };
    let mut p = progress(app);
    match result {
        Ok(bytes) => {
            p.phase = Phase::Ready;
            p.downloaded = bytes.len() as u64;
            p.bytes = Some(bytes);
            drop(p);
            note(app, format!("downloaded {} and checked its signature", update.version));
        }
        Err(error) => {
            let stage = match error {
                UpdaterError::Minisign(_)
                | UpdaterError::Base64(_)
                | UpdaterError::SignatureUtf8(_)
                | UpdaterError::SignedVersionMismatch { .. }
                | UpdaterError::MissingSignedVersion => Stage::Verify,
                _ => Stage::Download,
            };
            p.phase = Phase::Available;
            p.error = Some(Failure::new(stage, &error));
            drop(p);
            note(app, format!("downloading {} failed: {error}", update.version));
        }
    }
}

async fn install(app: &AppHandle) {
    let (update, bytes) = {
        let mut p = progress(app);
        if p.phase != Phase::Ready {
            return;
        }
        let (Some(update), Some(bytes)) = (p.update.clone(), p.bytes.take()) else {
            return;
        };
        p.phase = Phase::Installing;
        p.error = None;
        (update, bytes)
    };
    let worker = app.clone();
    let failed = tauri::async_runtime::spawn_blocking(move || install_now(&worker, &update, bytes))
        .await
        .unwrap_or_else(|error| Some((Failure::new(Stage::Install, error), None)));
    if let Some((failure, bytes)) = failed {
        let mut p = progress(app);
        p.phase = if bytes.is_some() {
            Phase::Ready
        } else {
            Phase::Available
        };
        p.bytes = bytes;
        p.error = Some(failure);
    }
}

/// Returns only when the update could not be installed: the current version keeps running, with its
/// server started again, and the package is handed back for another attempt.
fn install_now(app: &AppHandle, update: &Update, bytes: Vec<u8>) -> Option<(Failure, Option<Vec<u8>>)> {
    note(
        app,
        format!(
            "installing {} over {}: stopping the server",
            update.version, update.current_version
        ),
    );
    // The server must let go of the database and the data folder first, and on Windows its program
    // file, which the installer replaces.
    if let Err(message) = crate::server::stop(app) {
        note(app, format!("the server did not stop: {message}"));
        return Some(start_again(app, Failure::new(Stage::Stop, message), bytes));
    }
    note(app, "the server stopped; installing");
    // Windows: the installer starts, this process exits, and the installer opens the new version.
    if let Err(error) = update.install(&bytes) {
        note(app, format!("installing {} failed: {error}", update.version));
        return Some(start_again(app, Failure::new(Stage::Install, error), bytes));
    }
    note(app, format!("installed {}; restarting", update.version));
    // The restarted process inherits it (and the arguments, the port and the data folder).
    std::env::set_var(UPDATED_FROM_ENV, &update.current_version);
    app.restart()
}

fn start_again(app: &AppHandle, failure: Failure, bytes: Vec<u8>) -> (Failure, Option<Vec<u8>>) {
    match crate::server::restart(app) {
        Ok(()) => {
            note(app, "the current version runs again");
            (failure, Some(bytes))
        }
        Err(message) => {
            note(app, format!("the server did not start again: {message}"));
            (
                Failure::new(Stage::Restart, format!("{}; {message}", failure.message)),
                Some(bytes),
            )
        }
    }
}

/// Written to standard error and to update.log in the app's log folder.
pub fn note(app: &AppHandle, message: impl AsRef<str>) {
    let message = message.as_ref();
    eprintln!("[update] {message}");
    let Some(path) = log_path(app) else { return };
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(file, "{} {message}", utc_now());
    }
}

fn log_path(app: &AppHandle) -> Option<PathBuf> {
    Some(app.path().app_log_dir().ok()?.join("update.log"))
}

/// `YYYY-MM-DDTHH:MM:SSZ`, without a date library (civil date from days, H. Hinnant).
fn utc_now() -> String {
    let secs = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs());
    let (days, rest) = (secs / 86_400, secs % 86_400);
    let z = days as i64 + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}Z",
        rest / 3_600,
        rest % 3_600 / 60,
        rest % 60
    )
}
