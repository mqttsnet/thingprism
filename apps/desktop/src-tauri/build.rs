fn main() {
    // The app's own commands get permissions (allow-update-state, …) that only a capability can
    // grant: the shell gives them to the web UI in main.rs (`allow_web_ui`), and to nothing else.
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(&[
            "update_state",
            "update_check",
            "update_download",
            "update_install",
        ])),
    )
    .expect("failed to run the Tauri build script");
}
