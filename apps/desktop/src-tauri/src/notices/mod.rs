//! The system's own notifications for the page, and how long nobody has touched the computer.
//!
//! The page decides what is shown and when (`apps/web/src/features/notifications`); here is only what a
//! page cannot do itself. A click brings the window to the front and waits until the page takes it
//! (`notice_clicked`): the page does so when it opens, for the click that started the app, and whenever the
//! event `thingprism:notice` says that there is one.

mod system;

use std::sync::{Arc, Mutex};

use tauri::{AppHandle, Manager, State};

use system::{Click, Notice, OnClick, Permission, System};

use crate::window;

/// Longer texts are cut: a page that sent megabytes would only make the system slow.
const TITLE_MOST: usize = 200;
const BODY_MOST: usize = 500;

#[derive(Clone)]
pub struct Notices(Arc<Inner>);

struct Inner {
    system: System,
    /// What was clicked last, until the page takes it.
    waiting: Arc<Mutex<Option<Click>>>,
}

/// Called before the app runs: macOS tells of the click that started it only to who listens by then.
pub fn setup(app: &AppHandle) {
    let waiting: Arc<Mutex<Option<Click>>> = Arc::default();
    let on_click: OnClick = {
        let (app, waiting) = (app.clone(), waiting.clone());
        Arc::new(move |click| clicked(&app, &waiting, click))
    };
    let config = app.config();
    let name = config.product_name.as_deref().unwrap_or("ThingPrism");
    let system = System::new(&config.identifier, name, on_click);
    app.manage(Notices(Arc::new(Inner { system, waiting })));
}

fn clicked(app: &AppHandle, waiting: &Mutex<Option<Click>>, click: Click) {
    *waiting.lock().unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(click);
    window::show(app);
    let Some(window) = window::main(app) else { return };
    if let Err(error) = window.eval("window.dispatchEvent(new Event('thingprism:notice'))") {
        eprintln!("cannot tell the page about a click on a notification: {error}");
    }
}

/// Called when the app ends.
pub fn end(app: &AppHandle) {
    if let Some(notices) = app.try_state::<Notices>() {
        notices.0.system.end();
    }
}

/// Runs what may wait for the system, or for the user, away from the window's own thread.
async fn away<T: Send + 'static>(work: impl FnOnce() -> T + Send + 'static) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(work)
        .await
        .map_err(|error| error.to_string())
}

#[tauri::command]
pub async fn notice_permission(notices: State<'_, Notices>) -> Result<Permission, String> {
    let notices = notices.inner().clone();
    away(move || notices.0.system.permission()).await
}

#[tauri::command]
pub async fn notice_request(notices: State<'_, Notices>) -> Result<Permission, String> {
    let notices = notices.inner().clone();
    away(move || notices.0.system.request()).await
}

#[tauri::command]
pub async fn notice_show(notices: State<'_, Notices>, notice: Notice) -> Result<(), String> {
    let notices = notices.inner().clone();
    let notice = Notice {
        title: notice.title.chars().take(TITLE_MOST).collect(),
        body: notice.body.chars().take(BODY_MOST).collect(),
        ..notice
    };
    away(move || notices.0.system.show(&notice)).await?
}

#[tauri::command]
pub async fn notice_close(notices: State<'_, Notices>, ids: Vec<String>) -> Result<(), String> {
    let notices = notices.inner().clone();
    away(move || notices.0.system.close(&ids)).await
}

/// The click nobody has followed yet. It is given out once.
#[tauri::command]
pub fn notice_clicked(notices: State<'_, Notices>) -> Option<Click> {
    notices
        .0
        .waiting
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
        .take()
}

/// Opens the settings of the system where the user can allow notifications.
#[tauri::command]
pub async fn notice_settings(app: AppHandle) -> Result<(), String> {
    let app_id = app.config().identifier.clone();
    away(move || system::open_settings(&app_id)).await?
}

/// Not on the main thread: on Linux another program answers.
pub fn idle() -> Option<f64> {
    system::idle_seconds()
}

#[tauri::command]
pub async fn idle_seconds() -> Result<Option<f64>, String> {
    away(system::idle_seconds).await
}
