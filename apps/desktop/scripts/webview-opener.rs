//! Stands in for `powershell.exe` while `webview.mjs` drives the desktop app on Windows.
//!
//! The shell hands web and mail links to the system through the `open` crate, which on Windows runs
//! `powershell.exe` with the link in `OPEN_RS_TARGET`. The test compiles this program into a folder
//! that comes first on the app's PATH: it appends the link to the file named by
//! `THINGPRISM_WEBVIEW_OPENED` when it was compiled, one per line, instead of opening a browser.
//! Any other use of PowerShell is passed on to the real one.
//!
//!   THINGPRISM_WEBVIEW_OPENED=<file> rustc --edition 2021 -O -o <dir>\powershell.exe webview-opener.rs

use std::env;
use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::process::{exit, Command};

const RECORD: &str = env!("THINGPRISM_WEBVIEW_OPENED");

fn main() {
    if let Some(target) = env::var_os("OPEN_RS_TARGET") {
        let mut file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(RECORD)
            .expect("cannot open the record of opened links");
        writeln!(file, "{}", target.to_string_lossy()).expect("cannot record the link");
        return;
    }
    let windows = env::var_os("SystemRoot").map_or_else(|| PathBuf::from(r"C:\Windows"), PathBuf::from);
    let real = windows.join(r"System32\WindowsPowerShell\v1.0\powershell.exe");
    let code = match Command::new(real).args(env::args_os().skip(1)).status() {
        Ok(status) => status.code().unwrap_or(1),
        Err(error) => {
            eprintln!("cannot start Windows PowerShell: {error}");
            1
        }
    };
    exit(code);
}
