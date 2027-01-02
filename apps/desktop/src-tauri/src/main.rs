//! ThingPrism desktop shell.
//!
//! It holds no product logic: it starts the bundled server, shows its web UI in a window and does for it
//! what only a program on this computer can do. Every part has a file of its own; here they are put together.
//!
//! - `server`: the bundled server, started and stopped with the app; `port`: where it listens; `appimage`: what is
//!   particular when the app is a mounted file (Linux)
//! - `startup`: from the start of the program to the first page
//! - `window`, `downloads`: the main window, its links and what is saved from it; `awake`: its page goes on while it
//!   is hidden (macOS); `drawn`: a page that is not drawn any more comes back (macOS)
//! - `lock`: covers what is shown when nobody is there
//! - `menu`: the menu at the top of the screen (macOS)
//! - `views`: the official pages of accounts, each a stranger in a view of its own
//! - `line`: what only this app may ask the server
//! - `links`: `thingprism://…`
//! - `tray`, `autostart`: staying alive without a window, starting with the system
//! - `board`: the board on the desktop and the glance under the icon
//! - `identity`: is it really the owner who sits here
//! - `folder`: the system's folder dialog
//! - `update`: updates of the app itself
//! - `notices`: the system's own notifications, and how long nobody has touched the computer
//! - `settings`, `texts`: the few things the shell keeps and says by itself
//! - `commands`, `grants`: what the web UI may call, and nothing else

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(target_os = "linux")]
mod appimage;
mod autostart;
#[cfg(target_os = "macos")]
mod awake;
mod board;
mod commands;
mod downloads;
#[cfg(target_os = "macos")]
mod drawn;
mod folder;
mod grants;
mod identity;
mod line;
mod links;
mod lock;
#[cfg(target_os = "macos")]
mod menu;
mod notices;
mod port;
mod server;
mod settings;
mod startup;
mod texts;
mod tray;
mod update;
mod views;
mod window;

use tauri::RunEvent;

fn main() {
    let app = tauri::Builder::default()
        // Two instances would mean two servers on one database: show the one that runs instead, and pass
        // it `--update` when that was asked for.
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            window::show(app);
            if argv.iter().any(|arg| arg == update::CLI_FLAG) {
                update::from_command_line(app.clone());
            }
        }))
        .plugin(links::plugin())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_dialog::init())
        .plugin(autostart::plugin())
        .plugin(window::place_plugin())
        .manage(server::Server::default())
        .manage(settings::Kept::default())
        .manage(downloads::Downloads::default())
        .manage(links::Waiting::default())
        .manage(links::Offered::default())
        .manage(window::Page::default())
        .manage(tray::Shown::default())
        .manage(lock::Hidden::default())
        .manage(update::Updates::default())
        .invoke_handler(tauri::generate_handler![
            update::update_state,
            update::update_check,
            update::update_download,
            update::update_install,
            notices::notice_permission,
            notices::notice_request,
            notices::notice_show,
            notices::notice_close,
            notices::notice_clicked,
            notices::notice_settings,
            notices::idle_seconds,
            window::window_show,
            window::window_look,
            startup::window_let_in,
            links::link_take,
            lock::lock_get,
            lock::lock_set,
            lock::lock_open,
            autostart::autostart_get,
            autostart::autostart_set,
            tray::tray_get,
            tray::tray_set,
            tray::tray_fill,
            board::board_state,
            board::board_fill,
            board::board_ready,
            board::board_shape,
            board::board_drag,
            board::board_over,
            board::board_do,
            identity::identity_available,
            identity::identity_confirm,
            folder::pick_folder,
            views::web_view_support,
            views::web_view_open,
            views::web_view_bounds,
            views::web_view_show,
            views::web_view_hide,
            views::web_view_close,
            views::web_view_go,
            views::web_view_zoom,
            views::web_view_detach,
            views::web_view_attach,
        ])
        .setup(|app| {
            board::setup(app.handle());
            startup::begin(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to start ThingPrism");

    // What has to be there before the system's first event is set up here.
    notices::setup(app.handle());

    app.run(|app, event| match event {
        RunEvent::Exit => {
            views::end(app);
            notices::end(app);
            server::end(app);
        }
        // A click on the icon in the Dock, or opening the app once more.
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => window::show(app),
        _ => {}
    });
}
