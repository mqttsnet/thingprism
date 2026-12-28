//! Whether this desktop shows tray icons at all. GNOME does so only with an extension.

use std::time::Duration;

use zbus::blocking::{Connection, Proxy};

const WATCHER: &str = "org.kde.StatusNotifierWatcher";
/// When the system has just been signed in to, the desktop's own parts may still be on their way.
const PATIENCE: u32 = 20;

/// `patient`: the app was started by the system at sign-in and can wait a few seconds.
pub fn shown_by_the_desktop(patient: bool) -> Result<(), String> {
    for _ in 0..if patient { PATIENCE } else { 1 } {
        if ask().unwrap_or(false) {
            return Ok(());
        }
        if patient {
            std::thread::sleep(Duration::from_millis(250));
        }
    }
    Err("this desktop shows no tray icons".to_owned())
}

fn ask() -> zbus::Result<bool> {
    let bus = Connection::session()?;
    Proxy::new(&bus, WATCHER, "/StatusNotifierWatcher", WATCHER)?.get_property("IsStatusNotifierHostRegistered")
}
