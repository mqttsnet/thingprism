//! Links that begin with `thingprism://`, from a page in the browser or a message.
//!
//! Anybody can write one and any page can open it, so a link decides nothing: it brings the window up, and
//! for the one kind there is, `thingprism://join?…`, the page that asks whether to connect to that server.
//! It is handed on as it came, as untrusted text.

use std::sync::Mutex;

use tauri::plugin::Plugin;
use tauri::{AppHandle, Manager, Url, Wry};
use tauri_plugin_deep_link::DeepLinkExt;

use crate::window;

const SCHEME: &str = "thingprism";
/// An address and a code are far below it.
const LONGEST: usize = 2000;

pub fn plugin() -> impl Plugin<Wry> {
    tauri_plugin_deep_link::init()
}

/// What came before there was a page to show it.
#[derive(Default)]
pub struct Waiting(Mutex<Option<String>>);

pub fn setup(app: &AppHandle) {
    let own = app.clone();
    app.deep_link().on_open_url(move |event| {
        for url in event.urls() {
            open(&own, &url);
        }
    });
    // Windows and Linux start the app with the link as an argument.
    if let Ok(Some(urls)) = app.deep_link().get_current() {
        for url in urls {
            open(app, &url);
        }
    }
}

fn open(app: &AppHandle, url: &Url) {
    window::show(app);
    let Some(path) = page_for(url) else { return };
    if window::has_page(app) {
        window::open_page(app, &path);
    } else {
        *app.state::<Waiting>().0.lock().unwrap() = Some(path);
    }
}

/// The page the app starts with instead of the first one, when a link started it.
pub fn take_waiting(app: &AppHandle) -> Option<String> {
    app.state::<Waiting>().0.lock().unwrap().take()
}

fn page_for(url: &Url) -> Option<String> {
    let known = url.scheme() == SCHEME && url.host_str() == Some("join") && url.as_str().len() <= LONGEST;
    known.then(|| format!("/settings/devices?join={}", encoded(url.as_str())))
}

/// As `encodeURIComponent` does it, and a little more.
pub fn encoded(text: &str) -> String {
    text.bytes()
        .map(|byte| match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => char::from(byte).to_string(),
            _ => format!("%{byte:02X}"),
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page(link: &str) -> Option<String> {
        page_for(&Url::parse(link).unwrap())
    }

    #[test]
    fn a_link_opens_the_page_that_asks_and_nothing_else() {
        assert_eq!(
            page("thingprism://join?server=https%3A%2F%2Fai.example.com&code=K7QM-4TXP-22AB").unwrap(),
            "/settings/devices?join=thingprism%3A%2F%2Fjoin%3Fserver%3Dhttps%253A%252F%252Fai.example.com\
             %26code%3DK7QM-4TXP-22AB"
        );
        for other in [
            "thingprism://pair?code=1",
            "thingprism://",
            "https://join/?a",
            "thingprism://joined?x",
        ] {
            assert_eq!(page(other), None, "{other}");
        }
        assert_eq!(page(&format!("thingprism://join?code={}", "9".repeat(LONGEST))), None);
    }

    #[test]
    fn a_link_cannot_leave_its_place_in_the_address() {
        let path = page("thingprism://join?x=1#/../../admin&join=other").unwrap();
        assert_eq!(path.matches(['?', '#', '&']).count(), 1, "{path}");
        assert!(!encoded("');alert(1)//\u{2028}").contains(['\'', '(', '/', '\u{2028}']));
    }
}
