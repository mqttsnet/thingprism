//! What every system does with notifications in its own way. Nothing here knows of Tauri or of the
//! page, so each side can be tried alone.

use std::sync::Arc;

#[cfg(target_os = "macos")]
#[path = "macos.rs"]
mod platform;
#[cfg(windows)]
#[path = "windows.rs"]
mod platform;
#[cfg(target_os = "linux")]
#[path = "linux.rs"]
mod platform;

pub use platform::{idle_seconds, open_settings, System};

/// One notification. A later one with the same `id` replaces it.
#[derive(Clone, Debug, serde::Deserialize)]
pub struct Notice {
    pub id: String,
    pub title: String,
    pub body: String,
    pub sound: bool,
    /// The page it leads to, kept by the system so that a click still works after a restart.
    pub link: String,
}

/// The user has clicked the notification `id`.
#[derive(Clone, Debug, PartialEq, serde::Serialize)]
pub struct Click {
    pub id: String,
    pub link: String,
}

pub type OnClick = Arc<dyn Fn(Click) + Send + Sync>;

/// Whether the system shows what this app sends.
#[derive(Clone, Copy, Debug, PartialEq, serde::Serialize)]
#[serde(rename_all = "lowercase")]
#[allow(dead_code)] // not every system can give each of these answers
pub enum Permission {
    Granted,
    /// The user has switched them off.
    Denied,
    /// Nobody was asked yet.
    Default,
    /// The system takes none from this copy of the app, whatever the user wants: it has no signature, or
    /// runs from a folder for temporary files (where macOS moves an app that was only downloaded).
    Refused,
}
