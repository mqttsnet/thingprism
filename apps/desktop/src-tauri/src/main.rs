//! ThingPrism desktop shell.
//!
//! It holds no product logic: it starts the bundled server, shows its web UI in a window and does for it
//! what only a program on this computer can do. Every part has a file of its own; here they are put together.
//!
//! - `server`: the bundled server, started and stopped with the app
//! - `startup`: from the start of the program to the first page
//! - `window`: the main window, its links and its downloads
//! - `update`: updates of the app itself
//! - `notices`: the system's own notifications, and how long nobody has touched the computer
//! - `commands`, `grants`: what the web UI may call, and nothing else

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod commands;
mod grants;
mod notices;
mod server;
mod startup;
mod update;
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
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(server::Server::default())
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
        ])
        .setup(|app| {
            startup::begin(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to start ThingPrism");

    // What has to be there before the system's first event is set up here.
    notices::setup(app.handle());

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            notices::end(app);
            server::end(app);
        }
    });
}
