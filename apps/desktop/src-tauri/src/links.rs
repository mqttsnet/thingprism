//! Links that begin with `thingprism://`, from a page in the browser or a message.
//!
//! Anybody can write one and any page can open it, so a link decides nothing: it brings the window up, and
//! there are three kinds that open a page of it. `thingprism://join?…` opens the one that asks whether to connect to
//! that server; it is handed on as it came, as untrusted text. `thingprism://open?page=…`, optionally with
//! `account=…`, is what a widget of the system opens when it is clicked. `thingprism://add?…#key=…` offers an API key:
//! it is kept here until the page takes it (`link_take`), and never becomes part of an address, which would be in the
//! history and in the log of the server.

use std::sync::Mutex;

use tauri::plugin::Plugin;
use tauri::{AppHandle, Manager, Url, Wry};
use tauri_plugin_deep_link::DeepLinkExt;

use crate::{board, lock, window};

const SCHEME: &str = "thingprism";
/// An address and a code are far below it.
const LONGEST: usize = 2000;

pub fn plugin() -> impl Plugin<Wry> {
    tauri_plugin_deep_link::init()
}

/// With a key and the names of some models. The page reads a longer one as nothing, and says so.
const LONGEST_OFFER: usize = 4000;

/// What came before there was a page to show it.
#[derive(Default)]
pub struct Waiting(Mutex<Option<String>>);

/// An API key that a link offers, until the page takes it. The last one counts.
#[derive(Default)]
pub struct Offered(Mutex<Option<String>>);

/// Hands the offer to the page, once. Not while the app is locked: whoever sits there then is not known.
#[tauri::command]
pub fn link_take(app: AppHandle) -> Option<String> {
    if lock::is_locked(&app) {
        return None;
    }
    app.state::<Offered>().0.lock().unwrap().take()
}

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
    if let Some(offer) = offered_by(url) {
        *app.state::<Offered>().0.lock().unwrap() = Some(offer);
        if window::has_page(app) {
            window::tell_page(app, "link", &serde_json::json!({}));
        }
        return;
    }
    if let Some(what) = shown_by(url) {
        board::ask_page(app, what);
        return;
    }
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

/// The link as it came, as untrusted text. Of one that is too long only what it is.
fn offered_by(url: &Url) -> Option<String> {
    if url.scheme() != SCHEME || url.host_str() != Some("add") {
        return None;
    }
    let short = url.as_str().len() <= LONGEST_OFFER;
    Some(if short { url.as_str() } else { "thingprism://add" }.to_owned())
}

/// What a click on a widget opens, as the board says it: `page:<name>` or `account:<id>`.
fn shown_by(url: &Url) -> Option<String> {
    const PAGES: [&str; 5] = ["accounts", "usage", "pools", "work", "overview"];
    if url.scheme() != SCHEME || url.host_str() != Some("open") || url.as_str().len() > LONGEST {
        return None;
    }
    let of = |name: &str| {
        url.query_pairs()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.into_owned())
    };
    let page = of("page").filter(|page| PAGES.contains(&page.as_str()))?;
    let id = |text: &str| {
        (1..=64).contains(&text.len()) && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f' | b'-'))
    };
    match of("account") {
        None => Some(format!("page:{page}")),
        Some(account) => id(&account).then(|| format!("account:{account}")),
    }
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
    fn a_widget_opens_the_page_it_is_about_and_nothing_else() {
        let shown = |link: &str| shown_by(&Url::parse(link).unwrap());
        assert_eq!(shown("thingprism://open?page=usage").unwrap(), "page:usage");
        assert_eq!(
            shown("thingprism://open?page=accounts&account=019b2f0e-7c1a").unwrap(),
            "account:019b2f0e-7c1a"
        );
        for other in [
            "thingprism://open",
            "thingprism://open?page=settings",
            "thingprism://open?page=../usage",
            "thingprism://open?page=accounts&account=",
            "thingprism://open?page=accounts&account=x'",
            "thingprism://open?account=019b",
            "thingprism://join?page=usage",
            "https://open/?page=usage",
        ] {
            assert_eq!(shown(other), None, "{other}");
        }
        let long = format!("thingprism://open?page=accounts&account={}", "a".repeat(65));
        assert_eq!(shown(&long), None);
    }

    #[test]
    fn a_key_is_offered_to_the_page_and_is_in_no_address() {
        let link = "thingprism://add?name=x&url=https%3A%2F%2Fapi.example.com#key=sk-canary";
        let url = Url::parse(link).unwrap();
        assert_eq!(offered_by(&url).unwrap(), link);
        assert_eq!((page_for(&url), shown_by(&url)), (None, None));
        for other in ["thingprism://join?code=1", "thingprism://added?x", "https://add/?url=x"] {
            assert_eq!(offered_by(&Url::parse(other).unwrap()), None, "{other}");
        }
        let long = Url::parse(&format!("thingprism://add?name={}", "a".repeat(LONGEST_OFFER))).unwrap();
        assert_eq!(offered_by(&long).unwrap(), "thingprism://add");
    }

    #[test]
    fn a_link_cannot_leave_its_place_in_the_address() {
        let path = page("thingprism://join?x=1#/../../admin&join=other").unwrap();
        assert_eq!(path.matches(['?', '#', '&']).count(), 1, "{path}");
        assert!(!encoded("');alert(1)//\u{2028}").contains(['\'', '(', '/', '\u{2028}']));
    }
}
