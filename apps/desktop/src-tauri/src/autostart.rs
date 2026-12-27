//! 开机启动: opens the app when the user signs in to the computer, in the tray and without a window.

use tauri::plugin::TauriPlugin;
use tauri::{AppHandle, Wry};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

/// How the system starts the app then: no window until somebody asks for it.
pub const HIDDEN_FLAG: &str = "--hidden";

pub fn plugin() -> TauriPlugin<Wry> {
    tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![HIDDEN_FLAG]))
}

/// The entry names the program by its path. When the app was moved, or an update changed its place, the
/// entry is written again, so that the switch in the settings goes on telling the truth.
pub fn refresh(app: &AppHandle) {
    let autostart = app.autolaunch();
    if autostart.is_enabled().unwrap_or(false) {
        if let Err(error) = autostart.enable() {
            eprintln!("the entry for starting with the system was not renewed: {error}");
        }
    }
}

pub fn started_hidden() -> bool {
    std::env::args().any(|argument| argument == HIDDEN_FLAG)
}

#[tauri::command]
pub fn autostart_get(app: AppHandle) -> Result<bool, String> {
    app.autolaunch().is_enabled().map_err(|error| error.to_string())
}

/// Answers what the system says afterwards: it may refuse.
#[tauri::command]
pub fn autostart_set(app: AppHandle, enabled: bool) -> Result<bool, String> {
    let autostart = app.autolaunch();
    let was = autostart.is_enabled().map_err(|error| error.to_string())?;
    if was != enabled {
        if enabled {
            autostart.enable()
        } else {
            autostart.disable()
        }
        .map_err(|error| error.to_string())?;
    }
    let is = autostart.is_enabled().map_err(|error| error.to_string())?;
    if is == enabled {
        Ok(is)
    } else {
        Err("the system did not take the change".to_owned())
    }
}
