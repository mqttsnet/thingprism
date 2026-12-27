//! The menu at the top of the screen on macOS, in the language of the interface. Copy, paste and the like reach
//! a text field only through it. Windows and Linux have no menu of ours: there the page has everything.

use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder, PredefinedMenuItem, SubmenuBuilder};
use tauri::{AppHandle, Manager, Wry};

use crate::{lock, texts, tray, views, window};

const SETTINGS: &str = "menu:settings";
const ABOUT: &str = "menu:about";
const QUIT: &str = "menu:quit";
const CLOSE: &str = "menu:close";
const RELOAD: &str = "menu:reload";
/// The page changes its own size (设置 → 外观), so that what lies over it stays in its place.
const SIZES: [(&str, &str); 3] = [
    ("menu:larger", "larger"),
    ("menu:smaller", "smaller"),
    ("menu:normal", "normal"),
];

/// Builds it again, at the start and when the language changes.
pub fn set(app: &AppHandle) {
    if let Err(error) = build(app).and_then(|menu| app.set_menu(menu)) {
        eprintln!("the menu could not be made: {error}");
    }
}

fn build(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let words = texts::of(app).menu;
    let item = |id: &str, label: &str, keys: &str| {
        let item = MenuItemBuilder::with_id(id, label);
        if keys.is_empty() { item } else { item.accelerator(keys) }.build(app)
    };
    let own = SubmenuBuilder::new(app, "ThingPrism")
        .item(&item(ABOUT, words.about, "")?)
        .separator()
        .item(&item(SETTINGS, words.settings, "Cmd+,")?)
        .separator()
        .item(&PredefinedMenuItem::services(app, Some(words.services))?)
        .separator()
        .item(&PredefinedMenuItem::hide(app, Some(words.hide))?)
        .item(&PredefinedMenuItem::hide_others(app, Some(words.hide_others))?)
        .item(&PredefinedMenuItem::show_all(app, Some(words.show_all))?)
        .separator()
        .item(&item(QUIT, words.quit, "Cmd+Q")?)
        .build()?;
    let edit = SubmenuBuilder::new(app, words.edit)
        .item(&PredefinedMenuItem::undo(app, Some(words.undo))?)
        .item(&PredefinedMenuItem::redo(app, Some(words.redo))?)
        .separator()
        .item(&PredefinedMenuItem::cut(app, Some(words.cut))?)
        .item(&PredefinedMenuItem::copy(app, Some(words.copy))?)
        .item(&PredefinedMenuItem::paste(app, Some(words.paste))?)
        .item(&PredefinedMenuItem::select_all(app, Some(words.select_all))?)
        .build()?;
    let view = SubmenuBuilder::new(app, words.view)
        .item(&item(RELOAD, words.reload, "Cmd+R")?)
        .separator()
        .item(&item(SIZES[0].0, words.larger, "Cmd+=")?)
        .item(&item(SIZES[1].0, words.smaller, "Cmd+-")?)
        .item(&item(SIZES[2].0, words.normal, "Cmd+0")?)
        .separator()
        .item(&PredefinedMenuItem::fullscreen(app, Some(words.full_screen))?)
        .build()?;
    let windows = SubmenuBuilder::new(app, words.window)
        .item(&PredefinedMenuItem::minimize(app, Some(words.minimize))?)
        .item(&item(CLOSE, words.close, "Cmd+W")?)
        .build()?;
    MenuBuilder::new(app).items(&[&own, &edit, &view, &windows]).build()
}

/// Whether it was one of ours.
pub fn chosen(app: &AppHandle, id: &str) -> bool {
    if lock::is_locked(app) && !matches!(id, QUIT | CLOSE) {
        window::show(app);
        return true;
    }
    match id {
        SETTINGS => bring(app, "/settings/general"),
        ABOUT => bring(app, "/settings/about"),
        QUIT => tray::quit(app),
        CLOSE => close(app),
        RELOAD => {
            if !views::reload_front() {
                if let Some(window) = window::main(app) {
                    let _ = window.eval("window.location.reload()");
                }
            }
        }
        _ => {
            let Some((_, size)) = SIZES.iter().find(|(known, _)| *known == id) else {
                return false;
            };
            window::tell_page(app, "size", &serde_json::json!({ "change": size }));
        }
    }
    true
}

fn bring(app: &AppHandle, path: &str) {
    window::show(app);
    window::open_page(app, path);
}

/// The window in front: the main one goes to the tray, a page in a window of its own back to its place.
fn close(app: &AppHandle) {
    let front = app
        .windows()
        .into_values()
        .find(|window| window.is_focused().unwrap_or(false));
    if let Some(window) = front {
        let _ = window.close();
    }
}
