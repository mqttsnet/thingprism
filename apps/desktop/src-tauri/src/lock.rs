//! 离开时锁定: after five minutes without a touch the app covers what it shows, until the system confirms that
//! its owner is back (`identity`).
//!
//! It guards against somebody who comes by an open screen. The page draws the cover; the shell decides when,
//! hides the official pages and their windows, which lie above ours, and the board, and keeps the menus from saying
//! anything.
//! It is remembered: quitting and opening the app again is no way round it.

use std::collections::HashSet;
use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Manager, WebviewWindow};

use crate::{board, identity, notices, settings, tray, views, window};

const AWAY: Duration = Duration::from_secs(5 * 60);
const LOOK_EVERY: Duration = Duration::from_secs(10);

/// The windows that were hidden for it, to show them again.
#[derive(Default)]
pub struct Hidden(Mutex<HashSet<String>>);

#[derive(Serialize)]
pub struct LockState {
    /// The system can say who sits here; without that nothing could be opened again.
    available: bool,
    /// Locks when nobody is there.
    on: bool,
    locked: bool,
}

pub fn is_locked(app: &AppHandle) -> bool {
    settings::get(app).locked
}

/// Looks every few seconds how long nobody has touched the computer.
pub fn watch(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || loop {
        std::thread::sleep(LOOK_EVERY.min(away() / 2));
        let settings = settings::get(&app);
        let gone = || notices::idle().is_some_and(|seconds| seconds >= away().as_secs_f64());
        if settings.lock_away && !settings.locked && gone() && identity::is_available() {
            if let Err(error) = change(&app, true) {
                eprintln!("the app could not be locked: {error}");
            }
        }
    });
}

/// Five minutes; a build for development may be told otherwise, to try it.
fn away() -> Duration {
    let told = cfg!(debug_assertions)
        .then(|| std::env::var("THINGPRISM_LOCK_AFTER_SECONDS").ok()?.parse().ok())
        .flatten();
    told.map_or(AWAY, Duration::from_secs)
}

fn change(app: &AppHandle, locked: bool) -> Result<(), String> {
    settings::change(app, |settings| settings.locked = locked)?;
    let own = app.clone();
    if locked {
        // Before the page hears of it: what it sends then has no names.
        notices::take_away(app);
    }
    app.run_on_main_thread(move || {
        cover(&own, locked);
        board::again(&own);
        tray::again(&own);
        window::tell_page(&own, "lock", &serde_json::json!({ "locked": locked }));
    })
    .map_err(|error| error.to_string())?;
    eprintln!("[shell] {}", if locked { "locked" } else { "unlocked" });
    Ok(())
}

/// Hides official pages and every window but ours, or shows those windows again. The page brings back the
/// official page that lies in it.
fn cover(app: &AppHandle, locked: bool) {
    let hidden = app.state::<Hidden>();
    let mut hidden = hidden.0.lock().unwrap();
    for (label, window) in app.windows() {
        // The board and the glance go by themselves (`board::again`).
        if label == window::MAIN || board::WINDOWS.contains(&label.as_str()) {
            continue;
        }
        if locked && window.is_visible().unwrap_or(false) && window.hide().is_ok() {
            hidden.insert(label);
        } else if !locked && hidden.remove(&label) {
            let _ = window.show();
        }
    }
    if locked {
        views::hide_all();
    }
}

#[tauri::command(async)]
pub fn lock_get(app: AppHandle) -> LockState {
    let settings = settings::get(&app);
    LockState {
        available: identity::is_available(),
        on: settings.lock_away,
        locked: settings.locked,
    }
}

/// Switched off only by the owner: an app that was left open could be kept open otherwise.
#[tauri::command]
pub async fn lock_set(app: AppHandle, window: WebviewWindow, on: bool, reason: String) -> Result<bool, String> {
    if !on && settings::get(&app).lock_away && !identity::identity_confirm(window, reason).await? {
        return Ok(false);
    }
    settings::change(&app, |settings| settings.lock_away = on)?;
    Ok(true)
}

/// Whether it is open again.
#[tauri::command]
pub async fn lock_open(app: AppHandle, window: WebviewWindow, reason: String) -> Result<bool, String> {
    // Since it was locked the system may have lost its password or fingerprint. Then it guards nothing itself, and
    // the app would never open again.
    let gone = !tauri::async_runtime::spawn_blocking(identity::is_available)
        .await
        .unwrap_or(false);
    if !gone && !identity::identity_confirm(window, reason).await? {
        return Ok(false);
    }
    change(&app, false)?;
    Ok(true)
}
