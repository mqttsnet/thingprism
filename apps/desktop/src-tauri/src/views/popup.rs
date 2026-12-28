//! Windows an official page opens: mostly a sign-in at Google or Apple.
//!
//! Such a window talks to the page that opened it and closes itself, so it has to be a real one with
//! the same data and the same way out, which the system arranges when it is told who the opener is.
//! It is made here rather than by the web view library, because that would let it go anywhere.

use std::cell::RefCell;
use std::sync::atomic::{AtomicU32, Ordering};

use tauri::AppHandle;
use wry::{NewWindowFeatures, NewWindowResponse, WebView, WebViewBuilder};

use super::{behave, platform, told, Bounds, Told};

struct Popup {
    web: WebView,
    window: tauri::Window,
    /// The page it belongs to: when that one is closed, this one is, too.
    owner: String,
}

thread_local! {
    static OPEN: RefCell<Vec<Popup>> = const { RefCell::new(Vec::new()) };
}
static COUNT: AtomicU32 = AtomicU32::new(0);
const AT_MOST: usize = 4;

pub fn open(app: &AppHandle, about: &Told, features: &NewWindowFeatures) -> NewWindowResponse {
    if OPEN.with_borrow(|open| open.iter().filter(|popup| popup.owner == about.id).count()) >= AT_MOST {
        return NewWindowResponse::Deny;
    }
    match make(app, about, features) {
        Ok(response) => response,
        Err(error) => {
            eprintln!("a page could not open its window: {error}");
            NewWindowResponse::Deny
        }
    }
}

fn make(app: &AppHandle, about: &Told, features: &NewWindowFeatures) -> Result<NewWindowResponse, String> {
    let label = format!("popup-{}", COUNT.fetch_add(1, Ordering::Relaxed));
    let (width, height) = features.size.map_or((520.0, 680.0), |size| {
        (size.width.clamp(360.0, 1200.0), size.height.clamp(360.0, 1000.0))
    });
    let window = tauri::window::WindowBuilder::new(app, &label)
        .title(about.title.clone())
        .inner_size(width, height)
        .center()
        .build()
        .map_err(told)?;
    let all = Bounds {
        x: 0.0,
        y: 0.0,
        width,
        height,
    };
    let builder = platform::related(behave(WebViewBuilder::new(), app, about, None), &features.opener);
    let web = platform::build(builder.with_bounds(all.into()), &window)?;
    let native = platform::native(&web);
    platform::when_it_closes(&web, &window);
    let own = label.clone();
    window.on_window_event(move |event| match event {
        tauri::WindowEvent::Resized(_) => fill(&own),
        tauri::WindowEvent::Destroyed => forget(&own),
        _ => {}
    });
    let popup = Popup {
        web,
        window,
        owner: about.id.clone(),
    };
    OPEN.with_borrow_mut(|open| open.push(popup));
    Ok(NewWindowResponse::Create { webview: native })
}

fn fill(label: &str) {
    OPEN.with_borrow(|open| {
        let Some(popup) = open.iter().find(|popup| popup.window.label() == label) else {
            return;
        };
        let _ = super::cover(&popup.web, &popup.window);
    });
}

fn forget(label: &str) {
    let gone = OPEN.with_borrow_mut(|open| {
        let at = open.iter().position(|popup| popup.window.label() == label)?;
        Some(open.remove(at))
    });
    drop(gone);
}

pub fn close_all_of(owner: &str) {
    let gone: Vec<Popup> = OPEN.with_borrow_mut(|open| {
        let (gone, stay) = std::mem::take(open).into_iter().partition(|popup| popup.owner == owner);
        *open = stay;
        gone
    });
    for popup in gone {
        let window = popup.window.clone();
        drop(popup);
        let _ = window.destroy();
    }
}

/// Closes windows whose page has closed itself, where the system does not tell (`platform::ASKS`).
pub fn sweep() {
    OPEN.with_borrow(|open| {
        for popup in open {
            let window = popup.window.clone();
            let _ = popup.web.evaluate_script_with_callback("window.closed", move |said| {
                if said == "true" {
                    let _ = window.destroy();
                }
            });
        }
    });
}
