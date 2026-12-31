//! The few things the shell keeps for itself, in `desktop.json` beside the server's data: they are about
//! this computer, not about an account, and are needed before the server answers.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

use crate::board::Places;

const FILE: &str = "desktop.json";

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(default, rename_all = "camelCase")]
pub struct Settings {
    /// Closing the window leaves the app running in the tray.
    pub keep_running: bool,
    /// Somebody was told where the app is after the first close.
    pub told_where: bool,
    /// The interface's language as the page last said it: `zh-CN` or `en`.
    pub language: Option<String>,
    /// Whether the interface is dark, when that was chosen; none follows the system.
    pub dark: Option<bool>,
    /// Where the server listens, the same at every start (`port`).
    pub port: Option<u16>,
    /// The app locks when nobody has touched the computer for a while.
    pub lock_away: bool,
    /// It is locked now, also after the app was opened again.
    pub locked: bool,
    /// Where the board lies, for every arrangement of screens.
    pub board_places: Places,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            keep_running: true,
            told_where: false,
            language: None,
            dark: None,
            port: None,
            lock_away: false,
            locked: false,
            board_places: Places::default(),
        }
    }
}

#[derive(Default)]
pub struct Kept(Mutex<Option<(PathBuf, Settings)>>);

/// Reads the file. One that is missing or damaged counts as "nothing was changed".
pub fn load(app: &AppHandle, data_dir: &Path) {
    let path = data_dir.join(FILE);
    let settings = read(&path);
    *app.state::<Kept>().0.lock().unwrap() = Some((path, settings));
}

pub fn get(app: &AppHandle) -> Settings {
    let kept = app.state::<Kept>();
    let kept = kept.0.lock().unwrap();
    kept.as_ref().map(|(_, settings)| settings.clone()).unwrap_or_default()
}

/// Changes and writes them. When they cannot be written nothing is changed.
pub fn change(app: &AppHandle, with: impl FnOnce(&mut Settings)) -> Result<(), String> {
    let kept = app.state::<Kept>();
    let mut kept = kept.0.lock().unwrap();
    let (path, settings) = kept.as_mut().ok_or("the settings are not loaded yet")?;
    let mut next = settings.clone();
    with(&mut next);
    if next != *settings {
        write(path, &next).map_err(|error| error.to_string())?;
        *settings = next;
    }
    Ok(())
}

fn read(path: &Path) -> Settings {
    std::fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default()
}

/// Whole or not at all: a file cut off by a crash would lose every choice.
fn write(path: &Path, settings: &Settings) -> std::io::Result<()> {
    let draft = path.with_extension("json.new");
    let mut file = std::fs::File::create(&draft)?;
    file.write_all(&serde_json::to_vec_pretty(settings)?)?;
    file.sync_all()?;
    std::fs::rename(&draft, path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn choices_survive_and_a_damaged_file_does_not_stop_the_app() {
        let dir = std::env::temp_dir().join(format!("thingprism-settings-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join(FILE);
        assert_eq!(read(&path), Settings::default());
        assert!(read(&path).keep_running);

        let chosen = Settings {
            keep_running: false,
            told_where: true,
            language: Some("en".to_owned()),
            dark: Some(true),
            port: Some(18736),
            lock_away: true,
            locked: true,
            board_places: serde_json::from_str(
                r#"[["desk", { "screen": "desk", "right": true, "bottom": false, "x": 14, "y": 200.5 }]]"#,
            )
            .unwrap(),
        };
        write(&path, &chosen).unwrap();
        assert_eq!(read(&path), chosen);
        assert!(!path.with_extension("json.new").exists());

        // From a newer version, with something this one does not know, and from an older one.
        std::fs::write(&path, r#"{"keepRunning": false, "later": 1}"#).unwrap();
        assert!(!read(&path).keep_running);
        std::fs::write(&path, "{\"keepRun").unwrap();
        assert_eq!(read(&path), Settings::default());
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
