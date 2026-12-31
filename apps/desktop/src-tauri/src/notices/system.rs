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

/// One notification. A later one with the same `id` replaces it. What a system has no place for is left out.
#[derive(Clone, Debug, Default, serde::Deserialize)]
#[serde(default)]
pub struct Notice {
    pub id: String,
    /// Who it is about.
    pub title: String,
    /// Whose that is.
    pub subtitle: String,
    pub body: String,
    pub sound: bool,
    /// The page it leads to, kept by the system so that a click still works after a restart.
    pub link: String,
    /// The to-do behind it, kept for the same reason.
    pub matter: String,
    /// What it is about: those with the same one lie together.
    pub thread: String,
    pub buttons: Vec<Button>,
    /// A small PNG: what is left as a ring, or the logo of a vendor.
    pub picture: Vec<u8>,
    /// It takes the place of another one without disturbing anybody.
    pub quiet: bool,
}

#[derive(Clone, Debug, PartialEq, serde::Deserialize)]
pub struct Button {
    /// What the page knows it by.
    pub id: String,
    pub label: String,
}

/// The user has clicked the notification `id`, or one of its buttons.
#[derive(Clone, Debug, Default, PartialEq, serde::Serialize)]
pub struct Click {
    pub id: String,
    pub link: String,
    pub matter: String,
    pub button: Option<String>,
}

impl Notice {
    /// Without a line for whose it is: 「公司 · OpenAI」.
    #[cfg_attr(not(target_os = "linux"), allow(dead_code))]
    pub fn heading(&self) -> String {
        if self.subtitle.is_empty() {
            self.title.clone()
        } else {
            format!("{} · {}", self.title, self.subtitle)
        }
    }

    /// For the systems that hand back nothing but the button: what is clicked is known here.
    #[cfg_attr(target_os = "macos", allow(dead_code))]
    pub fn click(&self, button: Option<String>) -> Click {
        Click {
            id: self.id.clone(),
            link: self.link.clone(),
            matter: self.matter.clone(),
            button,
        }
    }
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
