//! macOS: the page of the main window goes on working while the window is hidden.
//!
//! It keeps the tray right and the notifications coming, and after 开机启动 its window was never seen at all.
//! `backgroundThrottling` in tauri.conf.json keeps WebKit from suspending it; but WebKit still puts the process of
//! a page nobody sees, and the one that loads for it, into the band of the system where they get a processor and
//! the disk only when nobody else wants them. On a busy Mac, as right after signing in, such a page stood still
//! for 44 seconds (measured on macOS 27.3).
//!
//! WebKit takes a page's process out of there for as long as a script that the app has called in it runs. So
//! there is always one, which waits and does nothing. It is in a world of its own, where the page cannot see it.

use block2::RcBlock;
use objc2::runtime::AnyObject;
use objc2::MainThreadMarker;
use objc2_foundation::{ns_string, NSError};
use objc2_web_kit::{WKContentWorld, WKWebView};
use tauri::WebviewWindow;

/// For the page that was just loaded; the next one needs it again. Without the name WebKit would find that nobody
/// can end the wait, and end it.
pub fn keep(window: &WebviewWindow) {
    let asked = window.with_webview(|web| {
        let mtm = MainThreadMarker::new().expect("web views belong to the main thread");
        let ended = RcBlock::new(|_: *mut AnyObject, _: *mut NSError| {});
        // SAFETY: Tauri gives the view of this window, alive for this call; the script takes and gives nothing.
        unsafe {
            let web: &WKWebView = &*web.inner().cast();
            web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler(
                ns_string!("await new Promise((end) => { globalThis.thingprismStaysAwake = end })"),
                None,
                None,
                &WKContentWorld::defaultClientWorld(mtm),
                Some(&ended),
            );
        }
    });
    if let Err(error) = asked {
        eprintln!("the page may stand still while the window is hidden: {error}");
    }
}
