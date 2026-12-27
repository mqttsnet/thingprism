//! 选择文件夹: the system's own dialog, for a page that needs a folder on this computer.

use std::path::{Path, PathBuf};

use tauri::{Manager, WebviewWindow};
use tauri_plugin_dialog::DialogExt;
use tokio::sync::oneshot;

/// The folder somebody chose, or null when they closed the dialog. `start` is what stands in the field
/// already, perhaps typed by hand: the dialog opens there, or in the nearest folder that exists.
#[tauri::command]
pub async fn pick_folder(
    window: WebviewWindow,
    title: String,
    start: Option<String>,
) -> Result<Option<String>, String> {
    let mut dialog = window.dialog().file().set_title(title).set_parent(&window);
    let home = window.path().home_dir().ok();
    if let Some(folder) = beginning(start.as_deref().unwrap_or_default(), home.as_deref()) {
        dialog = dialog.set_directory(folder);
    }
    let (chosen, answer) = oneshot::channel();
    dialog.pick_folder(move |folder| {
        let _ = chosen.send(folder);
    });
    let Some(folder) = answer.await.map_err(|error| error.to_string())? else {
        return Ok(None);
    };
    let path = folder.into_path().map_err(|error| error.to_string())?;
    match path.into_os_string().into_string() {
        Ok(path) => Ok(Some(path)),
        Err(_) => Err("the name of this folder cannot be written as text".to_owned()),
    }
}

/// Where the dialog opens: the folder itself, else the nearest one above it that exists, else home.
fn beginning(typed: &str, home: Option<&Path>) -> Option<PathBuf> {
    let typed = typed.trim();
    let path = match (typed.strip_prefix('~'), home) {
        (Some(rest), Some(home)) if rest.is_empty() || rest.starts_with(['/', '\\']) => {
            home.join(rest.trim_start_matches(['/', '\\']))
        }
        _ => PathBuf::from(typed),
    };
    if path.is_absolute() {
        // The root is above everything, and nobody means that when a folder is gone.
        let near = path
            .ancestors()
            .take_while(|folder| folder.parent().is_some())
            .find(|folder| folder.is_dir());
        if let Some(folder) = near {
            return Some(folder.to_owned());
        }
    }
    home.map(Path::to_owned)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_dialog_opens_where_the_field_points() {
        let home = std::env::temp_dir().canonicalize().unwrap();
        let project = home.join("thingprism-folder-test").join("shop");
        std::fs::create_dir_all(&project).unwrap();
        let at = |typed: &str| beginning(typed, Some(&home)).unwrap();

        assert_eq!(at(project.to_str().unwrap()), project);
        assert_eq!(at("~/thingprism-folder-test/shop"), project);
        assert_eq!(at("~"), home);
        // A folder that is gone, or is only being typed: the nearest one above it.
        assert_eq!(at(project.join("gone").join("deeper").to_str().unwrap()), project);
        // Nothing, a name alone, somebody else's home: one's own.
        for typed in ["", "   ", "shop", "~other/shop"] {
            assert_eq!(at(typed), home, "{typed:?}");
        }
        assert_eq!(beginning("", None), None);
        std::fs::remove_dir_all(home.join("thingprism-folder-test")).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn a_path_that_leads_nowhere_does_not_open_the_root() {
        let home = std::env::temp_dir();
        assert_eq!(beginning("/no-such-folder-here/shop", Some(&home)), Some(home));
    }
}
