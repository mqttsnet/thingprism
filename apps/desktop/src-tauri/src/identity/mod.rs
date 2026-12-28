//! 是不是本人: asks the system whether its owner sits here, before a one-time code or a key is shown.
//!
//! It guards against somebody who finds the screen open, not against a program: the page asks for it and
//! the page goes by the answer. Each system has its own way, in a file of its own: Touch ID or the password
//! on macOS, Windows Hello, and on Linux polkit with the user's password. Where the system has nothing, the
//! page leaves the setting out.

use serde::Serialize;
use tauri::WebviewWindow;

#[cfg_attr(target_os = "macos", path = "macos.rs")]
#[cfg_attr(windows, path = "windows.rs")]
#[cfg_attr(target_os = "linux", path = "linux.rs")]
mod system;

/// As much as fits into the system's dialog.
const REASON_LENGTH: usize = 200;

#[derive(Default, Serialize)]
pub struct Check {
    pub available: bool,
    /// What the system calls it, such as `Touch ID`; null for its ordinary password.
    pub name: Option<&'static str>,
}

#[tauri::command]
pub async fn identity_available() -> Check {
    tauri::async_runtime::spawn_blocking(system::available)
        .await
        .unwrap_or_default()
}

/// Asks the system, which may take a moment. Not on the main thread.
pub fn is_available() -> bool {
    system::available().available
}

/// Whether the owner confirmed it. False when they closed the dialog or could not; an error when the system
/// could not ask at all. Either way nothing is shown.
#[tauri::command]
pub async fn identity_confirm(window: WebviewWindow, reason: String) -> Result<bool, String> {
    let reason = one_line(&reason);
    tauri::async_runtime::spawn_blocking(move || system::confirm(&window, &reason))
        .await
        .map_err(|error| error.to_string())?
}

/// The text comes from a page: one line of it, without control characters.
fn one_line(reason: &str) -> String {
    let clean: String = reason
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .take(REASON_LENGTH)
        .collect();
    clean.trim().to_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_reason_is_one_short_line() {
        assert_eq!(one_line(" 查看\n验证码\u{7} "), "查看 验证码");
        assert_eq!(one_line(&"长".repeat(500)).chars().count(), REASON_LENGTH);
    }
}
