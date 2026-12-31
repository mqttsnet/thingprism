//! The small pictures on notifications. The systems take them as files, and only macOS keeps its own copy.

use std::path::{Path, PathBuf};

const SIGNATURE: &[u8] = b"\x89PNG\r\n\x1a\n";
/// Larger than any that the page draws.
const MOST: usize = 128 * 1024;

pub struct Pictures {
    folder: PathBuf,
}

impl Pictures {
    /// Whatever is in the folder is from an earlier run: its notifications are gone, or have a copy.
    pub fn new(folder: PathBuf) -> Self {
        let _ = std::fs::remove_dir_all(&folder);
        Self { folder }
    }

    /// `None`: there is none, or it cannot be shown. The notification goes out all the same.
    pub fn keep(&self, id: &str, png: &[u8]) -> Option<PathBuf> {
        if !png.starts_with(SIGNATURE) || png.len() > MOST {
            return None;
        }
        let path = self.path(id)?;
        std::fs::create_dir_all(&self.folder).ok()?;
        std::fs::write(&path, png).ok()?;
        Some(path)
    }

    pub fn forget(&self, id: &str) {
        if let Some(path) = self.path(id) {
            let _ = std::fs::remove_file(path);
        }
    }

    /// Where they would lie about after the notifications were taken away; macOS keeps those.
    #[cfg_attr(target_os = "macos", allow(dead_code))]
    pub fn forget_all(&self) {
        let _ = std::fs::remove_dir_all(&self.folder);
    }

    /// The ids are ours, but they come from a page: nothing in one may lead out of the folder.
    fn path(&self, id: &str) -> Option<PathBuf> {
        let plain = !id.is_empty() && id.len() <= 64 && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-');
        plain.then(|| self.folder.join(Path::new(id).with_extension("png")))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_small_pictures_in_their_own_folder() {
        let folder = std::env::temp_dir().join(format!("thingprism-pictures-{}", std::process::id()));
        let pictures = Pictures::new(folder.clone());
        let png = [SIGNATURE, b"rest"].concat();
        let path = pictures.keep("01a2-b", &png).expect("a picture");
        assert_eq!(path, folder.join("01a2-b.png"));
        assert_eq!(std::fs::read(&path).unwrap(), png);
        assert!(pictures.keep("../out", &png).is_none());
        assert!(pictures.keep("", &png).is_none());
        assert!(pictures.keep("other", b"<svg/>").is_none());
        assert!(pictures.keep("large", &[SIGNATURE, &[0; MOST]].concat()).is_none());
        pictures.forget("01a2-b");
        assert!(!path.exists());
        pictures.keep("again", &png).expect("a picture");
        Pictures::new(folder.clone());
        assert!(!folder.exists(), "what an earlier run has left");
    }
}
