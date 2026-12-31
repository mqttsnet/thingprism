//! The icon in the menu bar (macOS) or the tray (Windows, Linux), and staying alive behind it.
//!
//! The shell knows nothing about accounts: the page says what stands in the menu, in the language of the
//! interface, and hears which row was clicked. The page lives on while the window is hidden, so the menu
//! stays right; what it said last is there at once when the menu opens. Until a page has said anything the
//! menu has two rows, open and quit.

use std::error::Error;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::image::Image;
use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIcon, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, CloseRequestApi, Manager, Wry};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};

use crate::{board, lock, settings, texts, window};

const TRAY: &str = "main";
const OPEN: &str = "shell:open";
const QUIT: &str = "shell:quit";
/// The rows of the page have IDs of their own; this keeps them apart from the two above.
const ROW: &str = "row:";
/// More than fits on a screen helps nobody.
const MOST_ROWS: usize = 40;
const LONGEST_LABEL: usize = 80;

/// What the page wants to stand in the menu.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Content {
    /// `zh-CN` or `en`: the shell's own words follow it.
    language: String,
    /// Groups with a line between them.
    groups: Vec<Vec<Row>>,
    /// What to ask before quitting; null when nothing would be interrupted.
    quitting: Option<Question>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Row {
    /// Null for a row that only says something.
    id: Option<String>,
    label: String,
}

#[derive(Clone, Debug, Deserialize)]
pub struct Question {
    title: String,
    text: String,
    yes: String,
    no: String,
}

#[derive(Default)]
pub struct Shown(Mutex<Content>);

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TraySettings {
    keep_running: bool,
}

/// An error where nothing would show the icon: hiding the window behind it would lose the app.
pub fn setup(app: &AppHandle, patient: bool) -> Result<(), Box<dyn Error>> {
    #[cfg(target_os = "linux")]
    {
        linux::shown_by_the_desktop(patient)?;
        // The library that draws the icon is loaded when it is first used, and is missing on some systems.
        // The crate panics then; that must not take the app with it.
        std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| build(app)))
            .unwrap_or_else(|_| Err("the library for the tray (libayatana-appindicator3) is missing".into()))
    }
    #[cfg(not(target_os = "linux"))]
    {
        let _ = patient;
        build(app)
    }
}

#[cfg(target_os = "linux")]
#[path = "tray_linux.rs"]
mod linux;

fn build(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let menu = menu(app, &Content::default())?;
    let mut tray = TrayIconBuilder::with_id(TRAY)
        .tooltip("ThingPrism")
        .menu(&menu)
        .on_menu_event(|app, event| clicked(app, event.id().as_ref()))
        .on_tray_icon_event(|tray, event| {
            let app = tray.app_handle();
            // The menu shows what is known; the page is told to look whether that is still right.
            if let TrayIconEvent::Click {
                button_state: MouseButtonState::Down,
                button,
                ..
            } = event
            {
                window::tell_page(app, "tray", &serde_json::json!({ "opened": true }));
                if cfg!(windows) && button == MouseButton::Left && !board::has_glance(app) {
                    window::show(app);
                }
            }
            if let (TrayIconEvent::DoubleClick { .. }, true) = (&event, cfg!(windows)) {
                window::show(app);
            }
            board::icon(app, &event);
        });
    // macOS colours a one-colour icon itself, as the menu bar needs it.
    if cfg!(target_os = "macos") {
        tray = tray.icon_templated(template());
    } else {
        // Windows: the left button opens the window, the right one the menu, as everywhere there.
        tray = tray
            .icon(tauri::include_image!("icons/tray.png"))
            .show_menu_on_left_click(!cfg!(windows));
    }
    tray.build(app)?;
    Ok(())
}

pub fn icon(app: &AppHandle) -> Option<TrayIcon> {
    app.tray_by_id(TRAY)
}

/// The icon of the menu bar on macOS.
pub fn template() -> Image<'static> {
    tauri::include_image!("icons/tray-template.png")
}

/// Whether the left button opens the menu, as long as it has nothing else to show. On Windows it never does.
pub fn menu_on_click(icon: &TrayIcon, menu: bool) -> tauri::Result<()> {
    icon.set_show_menu_on_left_click(menu && !cfg!(windows))
}

fn exists(app: &AppHandle) -> bool {
    icon(app).is_some()
}

fn menu(app: &AppHandle, content: &Content) -> tauri::Result<Menu<Wry>> {
    let texts = texts::of(app);
    let mut menu = MenuBuilder::new(app)
        .item(&MenuItemBuilder::with_id(OPEN, texts.open).build(app)?)
        .separator();
    // Whose accounts are here is nobody's business while the app is locked.
    let groups = if lock::is_locked(app) {
        Vec::new()
    } else {
        rows(content)
    };
    for group in groups {
        for (id, label) in group {
            let item = match id {
                Some(id) => MenuItemBuilder::with_id(id, label).build(app)?,
                None => MenuItemBuilder::new(label).enabled(false).build(app)?,
            };
            menu = menu.item(&item);
        }
        menu = menu.separator();
    }
    menu.item(&MenuItemBuilder::with_id(QUIT, texts.quit).build(app)?)
        .build()
}

/// What of the page's rows is shown: groups that hold something, each label on one line.
fn rows(content: &Content) -> Vec<Vec<(Option<String>, String)>> {
    let mut left = MOST_ROWS;
    let mut groups = Vec::new();
    for group in &content.groups {
        let shown: Vec<_> = group
            .iter()
            .take(left)
            .map(|row| (row.id.as_ref().map(|id| format!("{ROW}{id}")), label(&row.label)))
            .collect();
        left -= shown.len();
        if !shown.is_empty() {
            groups.push(shown);
        }
    }
    groups
}

/// One line. An ampersand would underline the letter after it on Windows and Linux: written twice it is one.
fn label(text: &str) -> String {
    let mut line: String = text
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .take(LONGEST_LABEL)
        .collect();
    if text.chars().count() > LONGEST_LABEL {
        line.push('…');
    }
    line.replace('&', "&&")
}

fn clicked(app: &AppHandle, id: &str) {
    match id {
        OPEN => window::show(app),
        QUIT => quit(app),
        _ => {
            if let Some(id) = id.strip_prefix(ROW) {
                window::tell_page(app, "tray", &serde_json::json!({ "row": id }));
            }
        }
    }
}

/// Ends the app, after asking when the page has said that something would be interrupted.
pub fn quit(app: &AppHandle) {
    let question = app.state::<Shown>().0.lock().unwrap().quitting.clone();
    let Some(question) = question else {
        app.exit(0);
        return;
    };
    static ASKING: AtomicBool = AtomicBool::new(false);
    if ASKING.swap(true, Ordering::SeqCst) {
        return; // the question is there already
    }
    let ending = app.clone();
    let mut dialog = app
        .dialog()
        .message(question.text)
        .title(question.title)
        .buttons(MessageDialogButtons::OkCancelCustom(question.yes, question.no));
    if let Some(window) = window::main(app).filter(|window| window.is_visible().unwrap_or(false)) {
        dialog = dialog.parent(&window);
    }
    dialog.show(move |yes| {
        ASKING.store(false, Ordering::SeqCst);
        if yes {
            ending.exit(0);
        }
    });
}

/// The main window is to be closed: it only hides when the app stays in the tray, and quits otherwise.
pub fn closing(app: &AppHandle, api: &CloseRequestApi) {
    api.prevent_close();
    let kept = settings::get(app);
    if !kept.keep_running || !exists(app) {
        quit(app);
        return;
    }
    window::hide(app);
    eprintln!("[shell] hidden, still running");
    if !kept.told_where {
        let texts = texts::of(app);
        app.dialog()
            .message(texts.where_it_is)
            .title(texts.still_running)
            .buttons(MessageDialogButtons::OkCustom(texts.understood.to_owned()))
            .show(|_| {});
        if let Err(error) = settings::change(app, |settings| settings.told_where = true) {
            eprintln!("cannot remember that the tray was explained: {error}");
        }
    }
}

#[tauri::command]
pub fn tray_fill(app: AppHandle, content: Content) -> Result<(), String> {
    if settings::get(&app).language.as_deref() != Some(content.language.as_str()) {
        settings::change(&app, |settings| settings.language = Some(content.language.clone()))?;
        #[cfg(target_os = "macos")]
        crate::menu::set(&app);
    }
    *app.state::<Shown>().0.lock().unwrap() = content;
    fill(&app).map_err(|error| error.to_string())
}

/// The menu says something else since the app was locked or opened.
pub fn again(app: &AppHandle) {
    if let Err(error) = fill(app) {
        eprintln!("the tray's menu could not be made: {error}");
    }
}

fn fill(app: &AppHandle) -> tauri::Result<()> {
    let Some(tray) = app.tray_by_id(TRAY) else {
        return Ok(());
    };
    let content = app.state::<Shown>().0.lock().unwrap().clone();
    tray.set_menu(Some(menu(app, &content)?))
}

/// An error where there is no tray (some Linux desktops): the page then leaves the setting out.
#[tauri::command]
pub fn tray_get(app: AppHandle) -> Result<TraySettings, String> {
    if !exists(&app) {
        return Err("there is no tray here".to_owned());
    }
    Ok(TraySettings {
        keep_running: settings::get(&app).keep_running,
    })
}

#[tauri::command]
pub fn tray_set(app: AppHandle, keep_running: bool) -> Result<(), String> {
    settings::change(&app, |settings| settings.keep_running = keep_running)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn row(id: Option<&str>, label: &str) -> Row {
        Row {
            id: id.map(str::to_owned),
            label: label.to_owned(),
        }
    }

    #[test]
    fn a_page_cannot_pass_for_the_shell_or_flood_the_menu() {
        let content = Content {
            groups: vec![
                vec![],
                vec![row(Some("shell:quit"), "Codex 主力池 · 58%"), row(None, "两行\n字")],
                (0..100).map(|n| row(Some(&n.to_string()), "x")).collect(),
                vec![row(None, "zu viel")],
            ],
            ..Content::default()
        };
        let shown = rows(&content);
        assert_eq!(shown.len(), 2);
        assert_eq!(shown[0][0].0.as_deref(), Some("row:shell:quit"));
        assert_eq!(shown[0][1], (None, "两行 字".to_owned()));
        assert_eq!(shown.iter().map(Vec::len).sum::<usize>(), MOST_ROWS);
    }

    #[test]
    fn a_label_is_shown_as_it_was_written() {
        assert_eq!(label("R&D"), "R&&D");
        assert_eq!(label(&"长".repeat(200)).chars().count(), LONGEST_LABEL + 1);
        assert!(label(&"长".repeat(200)).ends_with('…'));
    }

    #[test]
    fn the_page_may_leave_out_what_it_does_not_need() {
        let content: Content =
            serde_json::from_str(r#"{"language": "en", "groups": [[{"id": null, "label": "a"}]], "quitting": null}"#)
                .unwrap();
        assert!(content.quitting.is_none());
        assert_eq!(content.groups[0][0].label, "a");
    }
}
