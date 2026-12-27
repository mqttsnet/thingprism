include!("src/commands.rs");

fn main() {
    println!("cargo:rerun-if-changed=src/commands.rs");
    let commands: Vec<&'static str> = COMMANDS.iter().flat_map(|(_, commands)| *commands).copied().collect();
    tauri_build::try_build(
        tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(commands.leak())),
    )
    .expect("failed to run the Tauri build script");
}
