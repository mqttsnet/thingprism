//! The system's own notifications for the page, and how long nobody has touched the computer.
//!
//! The page decides what is shown and when (`apps/web/src/features/notifications`); here is only what a
//! page cannot do itself. A click brings the window to the front and waits until the page takes it
//! (`notice_clicked`): the page does so when it opens, for the click that started the app, and whenever the
//! event `thingprism:notice` says that there is one. A button is answered by the page without the window,
//! which it brings up itself (`window_show`) where something has to be answered there.

mod pictures;
mod system;

use std::collections::VecDeque;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

use tauri::{AppHandle, Manager, State};

use system::{Click, Notice, OnClick, Permission, System};

use crate::{lock, window};

/// Longer texts are cut: a page that sent megabytes would only make the system slow.
const TITLE_MOST: usize = 200;
const BODY_MOST: usize = 500;
const LABEL_MOST: usize = 40;
const BUTTONS_MOST: usize = 2;
/// Nobody presses more before the page has taken the first.
const WAITING_MOST: usize = 10;
/// A page that is there takes a click at once. If it does not, somebody has to look.
const PATIENCE: Duration = Duration::from_millis(1500);
/// A button that nobody could answer for so long only leads to the thing: things have changed since.
const STILL_MEANT: Duration = Duration::from_secs(120);

#[derive(Clone)]
pub struct Notices(Arc<Inner>);

struct Inner {
    system: System,
    waiting: Waiting,
}

/// What was clicked, until the page takes it.
#[derive(Clone, Default)]
struct Waiting(Arc<Mutex<VecDeque<(Click, Instant)>>>);

impl Waiting {
    fn list(&self) -> MutexGuard<'_, VecDeque<(Click, Instant)>> {
        self.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn add(&self, click: Click, now: Instant) {
        let mut list = self.list();
        list.push_back((click, now));
        if list.len() > WAITING_MOST {
            list.pop_front();
        }
    }

    /// Each is given out once.
    fn take(&self, now: Instant) -> Option<Click> {
        let (mut click, at) = self.list().pop_front()?;
        if now.duration_since(at) > STILL_MEANT {
            click.button = None;
        }
        Some(click)
    }

    fn is_empty(&self) -> bool {
        self.list().is_empty()
    }
}

/// Called before the app runs: macOS tells of the click that started it only to who listens by then.
pub fn setup(app: &AppHandle) {
    let waiting = Waiting::default();
    let on_click: OnClick = {
        let (app, waiting) = (app.clone(), waiting.clone());
        Arc::new(move |click| clicked(&app, &waiting, click))
    };
    let config = app.config();
    let name = config.product_name.as_deref().unwrap_or("ThingPrism");
    let folder = app.path().app_cache_dir().unwrap_or_else(|_| std::env::temp_dir());
    let pictures = pictures::Pictures::new(folder.join("notices"));
    let system = System::new(&config.identifier, name, pictures, on_click);
    app.manage(Notices(Arc::new(Inner { system, waiting })));
}

fn clicked(app: &AppHandle, waiting: &Waiting, mut click: Click) {
    if lock::is_locked(app) {
        // Whoever sits here has not said who they are: they may open the window, which asks.
        click.button = None;
    }
    let to_answer = click.button.is_some();
    waiting.add(click, Instant::now());
    if !to_answer {
        window::show(app);
    }
    if let Some(window) = window::main(app) {
        if let Err(error) = window.eval("window.dispatchEvent(new Event('thingprism:notice'))") {
            eprintln!("cannot tell the page about a click on a notification: {error}");
        }
    }
    if to_answer {
        let (app, waiting) = (app.clone(), waiting.clone());
        std::thread::spawn(move || {
            std::thread::sleep(PATIENCE);
            if !waiting.is_empty() {
                // Nobody has signed in, or the page is not there yet.
                let shown = app.clone();
                let _ = app.run_on_main_thread(move || window::show(&shown));
            }
        });
    }
}

/// Everything that is still in the system's list, from earlier runs too: it has names in it. The page sends
/// again, without them, what it knows of.
pub fn take_away(app: &AppHandle) {
    if let Some(notices) = app.try_state::<Notices>() {
        notices.0.system.take_away();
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
    let notice = shortened(notice);
    away(move || notices.0.system.show(&notice)).await?
}

fn shortened(mut notice: Notice) -> Notice {
    let cut = |text: &str, most: usize| text.chars().take(most).collect::<String>();
    notice.title = cut(&notice.title, TITLE_MOST);
    notice.subtitle = cut(&notice.subtitle, TITLE_MOST);
    notice.body = cut(&notice.body, BODY_MOST);
    notice.buttons.truncate(BUTTONS_MOST);
    for button in &mut notice.buttons {
        if button.label.chars().count() > LABEL_MOST {
            button.label = cut(&button.label, LABEL_MOST - 1) + "…";
        }
    }
    notice
}

#[tauri::command]
pub async fn notice_close(notices: State<'_, Notices>, ids: Vec<String>) -> Result<(), String> {
    let notices = notices.inner().clone();
    away(move || notices.0.system.close(&ids)).await
}

/// The first click nobody has followed yet. The page asks until there is none.
#[tauri::command]
pub fn notice_clicked(notices: State<'_, Notices>) -> Option<Click> {
    notices.0.waiting.take(Instant::now())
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

#[cfg(test)]
mod tests {
    use super::*;
    use system::Button;

    fn click(id: &str) -> Click {
        Click {
            id: id.into(),
            button: Some("accept_switch".into()),
            ..Click::default()
        }
    }

    #[test]
    fn every_click_is_given_out_once_and_in_turn() {
        let (waiting, now) = (Waiting::default(), Instant::now());
        waiting.add(click("a"), now);
        waiting.add(click("b"), now);
        assert_eq!(waiting.take(now), Some(click("a")));
        assert_eq!(waiting.take(now), Some(click("b")));
        assert_eq!(waiting.take(now), None);
        for n in 0..WAITING_MOST + 5 {
            waiting.add(click(&n.to_string()), now);
        }
        assert_eq!(waiting.take(now), Some(click("5")), "the oldest are dropped");
    }

    #[test]
    fn a_button_that_nobody_could_answer_only_leads_there() {
        let (waiting, now) = (Waiting::default(), Instant::now());
        waiting.add(click("a"), now);
        let late = waiting.take(now + STILL_MEANT + Duration::from_secs(1)).unwrap();
        assert_eq!((late.id.as_str(), late.button), ("a", None));
    }

    #[test]
    fn what_a_page_sends_is_kept_short() {
        let button = |label: &str| Button {
            id: "look".into(),
            label: label.into(),
        };
        let notice = shortened(Notice {
            title: "长".repeat(5000),
            buttons: vec![button("去看看"), button(&"长".repeat(90)), button("三")],
            ..Notice::default()
        });
        assert_eq!(notice.title.chars().count(), TITLE_MOST);
        assert_eq!(notice.buttons.len(), BUTTONS_MOST);
        assert_eq!(notice.buttons[0].label, "去看看");
        assert_eq!(notice.buttons[1].label.chars().count(), LABEL_MOST);
    }

    /// The page and the shell come together, but a page may be older by one update.
    #[test]
    fn a_notice_of_an_older_page_is_taken() {
        let old = r#"{"id":"n","title":"t","body":"b","sound":true,"link":"/w/x","tomorrow":1}"#;
        let notice: Notice = serde_json::from_str(old).unwrap();
        assert_eq!((notice.title.as_str(), notice.subtitle.as_str()), ("t", ""));
        assert_eq!(notice.heading(), "t");
    }
}
