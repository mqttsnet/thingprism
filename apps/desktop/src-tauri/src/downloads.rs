//! Files the web UI and official pages save. A web view on its own drops them.
//!
//! They go to the Downloads folder under the name the server gave (` (1)` and so on when it is taken),
//! as in a browser, and the web UI is told with a `thingprism:download` event, `{ ok, name, path }`
//! (apps/web/src/shared/native/downloads.ts); a browser would show its own bar.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use tauri::AppHandle;

use crate::window;

/// Where each download is going, by address: macOS reports no path when one finishes.
#[derive(Default)]
pub struct Downloads(Mutex<HashMap<String, Vec<PathBuf>>>);

impl Downloads {
    pub fn started(&self, url: &str, destination: &Path) {
        let mut going = self.0.lock().unwrap();
        going.entry(url.to_owned()).or_default().push(destination.to_owned());
    }

    pub fn finished(&self, app: &AppHandle, url: &str, path: Option<PathBuf>, success: bool) {
        let started = self.arrived(url);
        let path = path.or(started);
        let detail = serde_json::json!({
            "ok": success,
            "name": path.as_deref().and_then(Path::file_name).map(|name| name.to_string_lossy()),
            "path": path.as_deref().map(|path| path.display().to_string()),
        });
        window::tell_page(app, "download", &detail);
    }

    fn arrived(&self, url: &str) -> Option<PathBuf> {
        let mut going = self.0.lock().unwrap();
        let paths = going.get_mut(url)?;
        let first = (!paths.is_empty()).then(|| paths.remove(0));
        if paths.is_empty() {
            going.remove(url);
        }
        first
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_same_address_twice_is_two_files() {
        let downloads = Downloads::default();
        downloads.started("u", Path::new("/d/a.zip"));
        downloads.started("u", Path::new("/d/a (1).zip"));
        assert_eq!(downloads.arrived("u"), Some(PathBuf::from("/d/a.zip")));
        assert_eq!(downloads.arrived("u"), Some(PathBuf::from("/d/a (1).zip")));
        assert_eq!(downloads.arrived("u"), None);
    }
}
