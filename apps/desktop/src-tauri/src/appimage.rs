//! An AppImage is a disk image that is there only while the app runs. The server is copied out of it once and
//! runs from the user's own folder:
//!
//! - relays and terminals of open windows are the same program and go on when the app is closed; their files
//!   would be gone with the image;
//! - on newer kernels (seen on 7.0) the server refuses to start from the image, because of a question about its
//!   file that is answered differently there.
//!
//! What the image sets for itself, such as the folders of its libraries, is not handed on: browsers and tools
//! started from here would look into it for theirs.

use std::ffi::OsString;
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// Set by the image without naming its folder.
const ITS_OWN: [&str; 4] = ["APPDIR", "APPIMAGE", "ARGV0", "GTK_THEME"];

pub struct Image {
    /// The file somebody downloaded.
    file: PathBuf,
    /// Where it is mounted.
    folder: PathBuf,
}

/// None for an installed package.
pub fn image() -> Option<Image> {
    let folder = PathBuf::from(std::env::var_os("APPDIR")?);
    let file = PathBuf::from(std::env::var_os("APPIMAGE")?);
    let here = std::env::current_exe().ok()?;
    here.starts_with(&folder).then_some(Image { file, folder })
}

impl Image {
    /// The server's folder, copied to `servers` when this image was not there before. Copies of other versions
    /// that nothing runs from any more are removed.
    pub fn beside(&self, folder: &Path, servers: &Path) -> io::Result<PathBuf> {
        let place = servers.join(self.name()?);
        if !place.exists() {
            let coming = servers.join(format!(".coming-{}", std::process::id()));
            let _ = fs::remove_dir_all(&coming);
            copy(folder, &coming)?;
            // Whole or not at all: a copy that was cut off would be a server that fails for ever.
            fs::rename(&coming, &place)?;
        }
        tidy(servers, &place);
        Ok(place)
    }

    /// Another image has another name, also when its version is the same.
    fn name(&self) -> io::Result<String> {
        let about = fs::metadata(&self.file)?;
        let changed = about
            .modified()?
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs();
        Ok(format!("{changed:x}-{:x}", about.len()))
    }

    /// What of the environment to change for programs that are started from here; none: leave it out.
    pub fn environment(
        &self,
        given: impl IntoIterator<Item = (OsString, OsString)>,
    ) -> Vec<(OsString, Option<OsString>)> {
        given
            .into_iter()
            .filter_map(|(name, value)| {
                if ITS_OWN.iter().any(|own| name == *own) {
                    return Some((name, None));
                }
                let kept: Vec<&[u8]> = value
                    .as_bytes()
                    .split(|byte| *byte == b':')
                    .filter(|part| !Path::new(std::ffi::OsStr::from_bytes(part)).starts_with(&self.folder))
                    .collect();
                let left = kept.join(&b':');
                if left == value.as_bytes() {
                    return None;
                }
                let empty = kept.iter().all(|part| part.is_empty());
                Some((name, (!empty).then(|| OsString::from_vec(left))))
            })
            .collect()
    }
}

fn copy(from: &Path, to: &Path) -> io::Result<()> {
    fs::create_dir_all(to)?;
    for entry in fs::read_dir(from)? {
        let entry = entry?;
        let target = to.join(entry.file_name());
        if entry.path().is_dir() {
            copy(&entry.path(), &target)?;
        } else {
            fs::copy(entry.path(), target)?; // with its permissions
        }
    }
    Ok(())
}

fn tidy(servers: &Path, current: &Path) {
    for entry in fs::read_dir(servers).into_iter().flatten().flatten() {
        let folder = entry.path();
        if folder != current && !somebody_runs_from(&folder) {
            let _ = fs::remove_dir_all(folder);
        }
    }
}

/// Programs of other users cannot be read and are none of ours.
fn somebody_runs_from(folder: &Path) -> bool {
    fs::read_dir("/proc")
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|process| fs::read_link(process.path().join("exe")).ok())
        .any(|program| program.starts_with(folder))
}

#[cfg(test)]
mod tests {
    use std::os::unix::fs::PermissionsExt;

    use super::*;

    fn folder(name: &str) -> PathBuf {
        let path = std::env::temp_dir().join(format!("thingprism-appimage-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        path
    }

    #[test]
    fn the_server_is_copied_once_and_older_ones_go() {
        let root = folder("copy");
        let (mounted, servers) = (root.join("mounted"), root.join("servers"));
        fs::create_dir_all(mounted.join("_internal")).unwrap();
        fs::write(mounted.join("server"), "program").unwrap();
        fs::set_permissions(mounted.join("server"), fs::Permissions::from_mode(0o755)).unwrap();
        fs::write(mounted.join("_internal/library"), "x").unwrap();
        fs::write(root.join("app"), "image").unwrap();
        let image = Image {
            file: root.join("app"),
            folder: mounted.clone(),
        };

        let first = image.beside(&mounted, &servers).unwrap();
        assert_eq!(fs::read_to_string(first.join("_internal/library")).unwrap(), "x");
        assert_eq!(
            fs::metadata(first.join("server")).unwrap().permissions().mode() & 0o777,
            0o755
        );
        fs::write(first.join("mark"), "still the same copy").unwrap();
        assert!(image.beside(&mounted, &servers).unwrap().join("mark").exists());

        fs::write(root.join("app"), "another image").unwrap();
        let second = image.beside(&mounted, &servers).unwrap();
        assert_ne!(first, second);
        assert!(!first.exists() && second.exists());
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn what_points_into_the_image_is_not_handed_on() {
        let image = Image {
            file: "/home/me/ThingPrism.AppImage".into(),
            folder: "/tmp/.mount_x".into(),
        };
        let given = [
            ("APPDIR", "/tmp/.mount_x"),
            ("PATH", "/tmp/.mount_x/usr/bin:/usr/bin:/bin"),
            ("GTK_PATH", "/tmp/.mount_x//usr/lib/gtk-3.0"),
            ("XDG_DATA_DIRS", "/tmp/.mount_x/usr/share:/usr/share:"),
            ("LD_LIBRARY_PATH", "/tmp/.mount_x/usr/lib:"),
            ("HOME", "/home/me"),
            ("MINE", "/tmp/.mount_xy"),
            ("EMPTY", ""),
        ]
        .map(|(name, value)| (OsString::from(name), OsString::from(value)));
        let changes: Vec<_> = image
            .environment(given)
            .into_iter()
            .map(|(name, value)| (name.into_string().unwrap(), value.map(|v| v.into_string().unwrap())))
            .collect();
        assert_eq!(
            changes,
            [
                ("APPDIR".to_owned(), None),
                ("PATH".to_owned(), Some("/usr/bin:/bin".to_owned())),
                ("GTK_PATH".to_owned(), None),
                ("XDG_DATA_DIRS".to_owned(), Some("/usr/share:".to_owned())),
                ("LD_LIBRARY_PATH".to_owned(), None),
            ]
        );
    }
}
