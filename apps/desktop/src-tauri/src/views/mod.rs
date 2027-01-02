//! Official pages (chatgpt.com and the like) inside our window, one view per account.
//!
//! The page is a stranger. Its view is made with the web view library itself and not with Tauri, so
//! nothing of Tauri is in it: no commands, no message channel, no injected objects. It has a data
//! store of its own, goes out through its own relay or not at all, and stays on the hosts its site
//! needs (`guard`). One fixed script from the server looks at it now and then, to see whether
//! somebody is signed in.
//!
//! The web UI names a view by its id only. Address, relay and password come over the private line.
//! It is told what happens through a `thingprism:web-view` event on its window.
//!
//! Web views belong to the main thread; everything here that touches one runs there.

mod guard;
#[cfg(not(windows))]
mod own_network;
#[cfg_attr(target_os = "macos", path = "macos.rs")]
#[cfg_attr(windows, path = "windows.rs")]
#[cfg_attr(all(unix, not(target_os = "macos")), path = "linux.rs")]
mod platform;
mod popup;

use std::cell::RefCell;
use std::collections::HashMap;
#[cfg(not(target_os = "macos"))]
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Sender};
use std::sync::Arc;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};
use wry::dpi::{LogicalPosition, LogicalSize};
use wry::{NewWindowResponse, PageLoadEvent, PermissionKind, PermissionResponse, Rect, WebView, WebViewBuilder};

use crate::downloads::Downloads;
use crate::line::{Line, Refusal, Trouble};
use crate::{lock, window};
use guard::Way;

const MAIN: &str = "main";
const WAIT: Duration = Duration::from_secs(15);
/// When nothing of a site has come by then, the web UI is told so. No system says it by itself, and an empty
/// page would be all there is to see.
const ARRIVES_WITHIN: Duration = Duration::from_secs(20);

/// What the server tells about a view (`ShellView` in modules/webviews/schemas.py).
#[derive(Clone, Deserialize)]
pub struct Told {
    pub id: String,
    pub title: String,
    pub url: String,
    pub hosts: Vec<String>,
    pub sign_in_hosts: Vec<String>,
    pub data_key: String,
    pub relay: Option<Relay>,
    /// WKWebView takes neither, so macOS never looks at them (`platform::LOCALE`, `TIMEZONE`).
    #[cfg_attr(not(windows), expect(dead_code))]
    pub locale: Option<String>,
    #[cfg_attr(not(windows), expect(dead_code))]
    pub timezone: Option<String>,
    pub geolocation: String,
    pub zoom: u32,
    pub reading_script: String,
    pub reading_every_seconds: u64,
}

#[derive(Clone, Deserialize)]
pub struct Relay {
    pub host: String,
    pub port: u16,
    pub username: Option<String>,
    pub password: Option<String>,
}

#[derive(Clone, Copy, Deserialize)]
pub struct Bounds {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

fn bounds_valid(b: Bounds) -> bool {
    b.width >= 24.0 && b.height >= 24.0
}

fn bounds_same(a: Bounds, b: Bounds) -> bool {
    (a.x - b.x).abs() < 0.5
        && (a.y - b.y).abs() < 0.5
        && (a.width - b.width).abs() < 0.5
        && (a.height - b.height).abs() < 0.5
}

impl From<Bounds> for Rect {
    fn from(b: Bounds) -> Self {
        Rect {
            position: LogicalPosition::new(b.x, b.y).into(),
            size: LogicalSize::new(b.width.max(1.0), b.height.max(1.0)).into(),
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Support {
    /// Pages can be shown inside the window, each with its own data and its own way out.
    pub native: bool,
    /// The account's language and time zone reach the page.
    pub locale: bool,
    pub timezone: bool,
}

struct View {
    web: WebView,
    /// Where its data is, on systems that keep it in a folder. Must live as long as the view.
    _data: Option<wry::WebContext>,
    home: String,
    /// Its own window, while it is detached.
    window: Option<tauri::Window>,
    bounds: Bounds,
    /// It is the one somebody looks at in the main window.
    shown: bool,
    /// When the site was last asked for its page from the beginning.
    asked: Instant,
    /// Something of the site has come since.
    arrived: Arc<AtomicBool>,
}

impl View {
    fn asks_again(&mut self) {
        self.asked = Instant::now();
        self.arrived.store(false, Ordering::Relaxed);
    }
}

thread_local! {
    static VIEWS: RefCell<HashMap<String, View>> = RefCell::new(HashMap::new());
}

/// Runs on the main thread and waits for the result. Only for calls from other threads.
fn on_main<T: Send + 'static>(
    app: &AppHandle,
    work: impl FnOnce(&AppHandle) -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    let (tell, hear) = mpsc::channel();
    let own = app.clone();
    app.run_on_main_thread(move || {
        let _ = tell.send(work(&own));
    })
    .map_err(|error| error.to_string())?;
    hear.recv_timeout(WAIT)
        .map_err(|_| "the window did not answer".to_owned())?
}

fn with_view<T>(id: &str, work: impl FnOnce(&mut View) -> Result<T, String>) -> Result<T, String> {
    VIEWS.with_borrow_mut(|views| work(views.get_mut(id).ok_or("this page is not open")?))
}

fn told(error: impl std::fmt::Display) -> String {
    error.to_string()
}

// ---------------------------------------------------------------- commands of the web UI

#[tauri::command]
pub fn web_view_support() -> Support {
    Support {
        native: platform::available(),
        locale: platform::LOCALE,
        timezone: platform::TIMEZONE,
    }
}

/// Opens the page over the given part of the window, or brings back the one that is open. When the server
/// says no, its reason is the error, for the page to put into words. Null: it did not work here; what
/// happened is in the log.
#[tauri::command]
pub async fn web_view_open(app: AppHandle, id: String, bounds: Bounds) -> Result<(), Option<Refusal>> {
    let line = app.state::<Line>().inner().clone();
    let id = clean(&id).map_err(|_| None)?;
    // Fast path: if this view already lives on the main thread, keep its DOM/scroll/session completely
    // untouched without hitting the server again; only reposition if valid bounds actually changed.
    let existing = id.to_owned();
    let already = on_main(&app, move |app| {
        VIEWS.with_borrow_mut(|views| match views.get_mut(&existing) {
            Some(view) => {
                if bounds_valid(bounds) && !bounds_same(view.bounds, bounds) {
                    view.bounds = bounds;
                    if view.window.is_none() {
                        if let Some(main) = app.get_window(MAIN) {
                            let _ = place(&view.web, &main, bounds);
                        }
                    }
                }
                Ok(true)
            }
            None => Ok(false),
        })
    })
    .unwrap_or(false);
    if already {
        return Ok(());
    }
    let about: Told = line.get(&format!("/web-views/{id}")).map_err(|trouble| {
        eprintln!("a page is not opened: {trouble}");
        match trouble {
            Trouble::Refused(refusal) => Some(refusal),
            Trouble::Broken(_) => None,
        }
    })?;
    let start = about.clone();
    let (tell, hear) = mpsc::channel();
    let made = on_main(&app, move |app| open(app, &about, bounds, tell)).and_then(|made| {
        if made {
            hear.recv_timeout(WAIT)
                .map_err(|_| "the page could not be set up".to_owned())??;
        }
        Ok(made)
    });
    match made {
        Ok(true) => {
            report(&app, &start.id, "open", "");
            watch(app, line, start);
            Ok(())
        }
        Ok(false) => Ok(()),
        Err(error) => {
            let id = start.id.clone();
            let _ = on_main(&app, move |app| {
                drop_view(app, &id);
                Ok(())
            });
            eprintln!("a page could not be opened: {error}");
            report(&app, &start.id, "failed", &error);
            Err(None)
        }
    }
}

#[tauri::command]
pub async fn web_view_bounds(app: AppHandle, id: String, bounds: Bounds) -> Result<(), String> {
    if !bounds_valid(bounds) {
        return Ok(());
    }
    on_main(&app, move |app| {
        with_view(&id, |view| {
            if bounds_same(view.bounds, bounds) {
                return Ok(());
            }
            view.bounds = bounds;
            if view.window.is_some() {
                return Ok(());
            }
            let main = app.get_window(MAIN).ok_or("the main window is gone")?;
            place(&view.web, &main, bounds)
        })
    })
}

/// Shows one page (repositioning only if valid bounds changed) and hides previously visible siblings
/// AFTER the target is visible so switching tabs never flashes blank frames or triggers spurious resizes.
#[tauri::command]
pub async fn web_view_show(app: AppHandle, id: String, bounds: Option<Bounds>) -> Result<(), String> {
    if lock::is_locked(&app) {
        return Err("the app is locked".to_owned());
    }
    on_main(&app, move |app| {
        let main = app.get_window(MAIN);
        VIEWS.with_borrow_mut(|views| {
            if let Some(target) = views.get_mut(&id) {
                if target.window.is_none() {
                    if let Some(next) = bounds {
                        if bounds_valid(next) && !bounds_same(target.bounds, next) {
                            target.bounds = next;
                            if let Some(ref main) = main {
                                place(&target.web, main, next)?;
                            }
                        }
                    }
                    if !target.shown {
                        target.shown = true;
                        target.web.set_visible(true).map_err(told)?;
                    }
                    let _ = target.web.focus();
                }
            }
            for (other, view) in views.iter_mut() {
                if other != &id && view.window.is_none() && view.shown {
                    view.shown = false;
                    view.web.set_visible(false).map_err(told)?;
                }
            }
            Ok(())
        })
    })
}

/// Hides one page, or all of them (`id` empty): while a dialog of ours is open, since it would
/// otherwise be under the page.
#[tauri::command]
pub async fn web_view_hide(app: AppHandle, id: Option<String>) -> Result<(), String> {
    on_main(&app, move |_| {
        VIEWS.with_borrow_mut(|views| {
            for (each, view) in views {
                if view.window.is_none() && view.shown && id.as_ref().is_none_or(|id| id == each) {
                    view.shown = false;
                    view.web.set_visible(false).map_err(told)?;
                }
            }
            Ok(())
        })
    })
}

#[tauri::command]
pub async fn web_view_close(app: AppHandle, id: String) -> Result<(), String> {
    on_main(&app, move |app| {
        close(app, &id);
        Ok(())
    })
}

#[tauri::command]
pub async fn web_view_go(app: AppHandle, id: String, action: String) -> Result<(), String> {
    on_main(&app, move |_| {
        with_view(&id, |view| match action.as_str() {
            "reload" => {
                view.asks_again();
                view.web.reload().map_err(told)
            }
            "home" => {
                view.asks_again();
                view.web.load_url(&view.home).map_err(told)
            }
            "back" => view.web.evaluate_script("history.back()").map_err(told),
            "forward" => view.web.evaluate_script("history.forward()").map_err(told),
            _ => Err("unknown action".into()),
        })
    })
}

#[tauri::command]
pub async fn web_view_zoom(app: AppHandle, id: String, percent: u32) -> Result<(), String> {
    on_main(&app, move |_| {
        with_view(&id, |view| {
            view.web.zoom(f64::from(percent.clamp(50, 200)) / 100.0).map_err(told)
        })
    })
}

/// Gives the page a window of its own. It stays signed in and where it is.
#[tauri::command]
pub async fn web_view_detach(app: AppHandle, id: String, title: String) -> Result<(), String> {
    on_main(&app, move |app| detach(app, &id, &title))
}

#[tauri::command]
pub async fn web_view_attach(app: AppHandle, id: String, bounds: Bounds) -> Result<(), String> {
    on_main(&app, move |app| attach(app, &id, Some(bounds)))
}

// ---------------------------------------------------------------- on the main thread

/// An id is a UUID and ends up in a path.
fn clean(id: &str) -> Result<&str, String> {
    let fine = id.len() <= 40 && id.chars().all(|c| c.is_ascii_hexdigit() || c == '-');
    fine.then_some(id).ok_or_else(|| "not a page".to_owned())
}

/// The server chooses another way for such an account already; this holds whatever it says.
const fn may_open(has_proxy: bool, holds_the_proxy: bool) -> bool {
    !has_proxy || holds_the_proxy
}

/// True: a new view was made. `ready` then hears when it was told to load its page, or why it was not.
fn open(app: &AppHandle, about: &Told, bounds: Bounds, ready: Sender<Result<(), String>>) -> Result<bool, String> {
    let known = VIEWS.with_borrow_mut(|views| match views.get_mut(&about.id) {
        Some(view) => {
            view.bounds = bounds;
            if view.window.is_none() {
                let _ = app.get_window(MAIN).map(|main| place(&view.web, &main, bounds));
            }
            true
        }
        None => false,
    });
    if known {
        return Ok(false);
    }
    if !may_open(about.relay.is_some(), platform::HOLDS_THE_PROXY) {
        return Err("not with a proxy on this system: it was not measured whether everything goes through it".into());
    }
    let window = app.get_window(MAIN).ok_or("the main window is gone")?;
    let mut data = platform::data(app, about)?;
    let arrived = Arc::new(AtomicBool::new(false));
    let builder = match data.as_mut() {
        Some(context) => WebViewBuilder::new_with_web_context(context),
        None => WebViewBuilder::new(),
    };
    let builder = platform::configure(behave(builder, app, about, Some(&arrived)), about)?;
    let web = platform::build(builder.with_bounds(bounds.into()), &window)?;
    place(&web, &window, bounds)?;
    let native = platform::native(&web);
    let view = View {
        web,
        _data: data,
        home: about.url.clone(),
        window: None,
        bounds,
        shown: false,
        asked: Instant::now(),
        arrived: arrived.clone(),
    };
    VIEWS.with_borrow_mut(|views| views.insert(about.id.clone(), view));
    // Nothing has been loaded so far: the page must not send a byte before its way out is set. It may be
    // ready at once or later, and somebody may have closed it by then.
    let (id, url, zoom) = (about.id.clone(), about.url.clone(), about.zoom);
    let has_proxy = about.relay.is_some();
    platform::prepare(&native, about, move |held| {
        let site = id.clone();
        let load = move || {
            with_view(&site, |view| {
                view.web.load_url(&url).map_err(told)?;
                if zoom != 100 {
                    let _ = view.web.zoom(f64::from(zoom.clamp(50, 200)) / 100.0);
                }
                Ok(())
            })
        };
        match held {
            Ok(()) if has_proxy => without_webrtc(&id, ready, load),
            Ok(()) => drop(ready.send(load())),
            Err(error) => drop(ready.send(Err(error))),
        }
    });
    Ok(true)
}

/// Loads a page with a proxy only when the view has no WebRTC, which would go beside it. It was switched off;
/// this asks the view itself, while it is empty and nobody else's script is in it, because the switch may be
/// missing or without effect in another version of the library.
fn without_webrtc(
    id: &str,
    ready: Sender<Result<(), String>>,
    load: impl FnOnce() -> Result<(), String> + Send + 'static,
) {
    let waiting = ready.clone();
    let asked = with_view(id, |view| {
        platform::ask(&view.web, "typeof RTCPeerConnection", move |said| {
            let _ = waiting.send(if has_no_webrtc(&said) {
                load()
            } else {
                Err(format!(
                    "WebRTC could not be switched off ({said}): it would go beside the proxy"
                ))
            });
        })
    });
    if let Err(error) = asked {
        let _ = ready.send(Err(error));
    }
}

/// The answer is JSON. Anything but a clear "no" counts as a yes.
fn has_no_webrtc(said: &str) -> bool {
    said.trim() == "\"undefined\""
}

/// What every page does, whatever the system. `reports`: the web UI is told about it, and the flag is set
/// when something of the site comes; none for windows the page opens.
fn behave<'a>(
    builder: WebViewBuilder<'a>,
    app: &AppHandle,
    about: &Told,
    reports: Option<&Arc<AtomicBool>>,
) -> WebViewBuilder<'a> {
    let hosts: Vec<String> = about.hosts.iter().chain(&about.sign_in_hosts).cloned().collect();
    let for_new = hosts.clone();
    let asks_where = about.geolocation == "ask";
    let (opening, opener) = (app.clone(), about.clone());
    let (starting, finishing) = (app.clone(), app.clone());
    let builder = match reports {
        Some(arrived) => reporting(builder, app, &about.id, arrived.clone()),
        None => builder,
    };
    builder
        // An empty view is white. The web UI shows it once something has come; a window the page opens has nobody
        // to do that.
        .with_visible(reports.is_none())
        .with_focused(false)
        .with_devtools(cfg!(debug_assertions))
        .with_clipboard(true)
        .with_navigation_handler(move |address| match guard::way(&address, &hosts) {
            Way::Here => true,
            Way::Outside => {
                outside(&address);
                false
            }
            Way::Nowhere => false,
        })
        .with_new_window_req_handler(move |address, features| match guard::way(&address, &for_new) {
            Way::Here => popup::open(&opening, &opener, &features),
            Way::Outside => {
                outside(&address);
                NewWindowResponse::Deny
            }
            Way::Nowhere => NewWindowResponse::Deny,
        })
        .with_permission_handler(move |kind| match kind {
            // Asked by the system or the web view, never granted here.
            PermissionKind::Microphone | PermissionKind::Camera => PermissionResponse::Default,
            PermissionKind::Geolocation if asks_where => PermissionResponse::Default,
            _ => PermissionResponse::Deny,
        })
        .with_download_started_handler(move |url, destination| {
            starting.state::<Downloads>().started(&url, destination);
            true
        })
        .with_download_completed_handler(move |url, path, success| {
            finishing.state::<Downloads>().finished(&finishing, &url, path, success);
        })
}

fn reporting<'a>(
    builder: WebViewBuilder<'a>,
    app: &AppHandle,
    id: &str,
    arrived: Arc<AtomicBool>,
) -> WebViewBuilder<'a> {
    let (loading, titles) = (app.clone(), app.clone());
    let (id, title_id) = (id.to_owned(), id.to_owned());
    builder
        .with_on_page_load_handler(move |event, address| {
            arrived.store(true, Ordering::Relaxed);
            let detail = serde_json::json!({
                "type": "state",
                "id": id,
                "loading": matches!(event, PageLoadEvent::Started),
                "address": without_query(&address),
            });
            window::tell_page(&loading, "web-view", &detail);
        })
        .with_document_title_changed_handler(move |title| {
            let title: String = title.chars().take(120).collect();
            let detail = serde_json::json!({ "type": "title", "id": title_id, "title": title });
            window::tell_page(&titles, "web-view", &detail);
        })
}

fn outside(address: &str) {
    if let Ok(url) = tauri::Url::parse(address) {
        window::open_outside(&url);
    }
}

/// Queries of sign-ins hold codes; nobody needs them.
fn without_query(address: &str) -> String {
    address.split(['?', '#']).next().unwrap_or_default().to_owned()
}

fn close(app: &AppHandle, id: &str) {
    if drop_view(app, id) {
        report(app, id, "closed", "");
    }
}

/// Whether there was one.
fn drop_view(_app: &AppHandle, id: &str) -> bool {
    let view = VIEWS.with_borrow_mut(|views| views.remove(id));
    let Some(view) = view else { return false };
    let window = view.window.clone();
    popup::close_all_of(id);
    drop(view);
    if let Some(window) = window {
        let _ = window.destroy();
    }
    true
}

/// Our own page starts anew and knows of no view: none may stay on top of it. It shows again what it needs.
pub fn hide_all() {
    VIEWS.with_borrow_mut(|views| {
        for view in views.values_mut().filter(|view| view.window.is_none()) {
            view.shown = false;
            let _ = view.web.set_visible(false);
        }
    });
}

/// Loads the page again that somebody looks at: the one in front in a window of its own, or the one shown in the
/// main window. False: there is none. For the menu, on the main thread.
#[cfg(target_os = "macos")]
pub fn reload_front() -> bool {
    VIEWS.with_borrow(|views| {
        let own = views.values().find(|view| {
            view.window
                .as_ref()
                .is_some_and(|window| window.is_focused().unwrap_or(false))
        });
        let front = own.or_else(|| views.values().find(|view| view.window.is_none() && view.shown));
        front.is_some_and(|view| view.web.reload().is_ok())
    })
}

/// All of them by their ids, for what is looked after from outside. On the main thread, and not to be kept.
#[cfg(target_os = "macos")]
pub fn native() -> Vec<(String, objc2::rc::Retained<objc2_web_kit::WKWebView>)> {
    VIEWS.with_borrow(|views| {
        let all = views.iter();
        all.map(|(id, view)| (id.clone(), platform::native(&view.web)))
            .collect()
    })
}

/// The app ends: the views go before the window they are in.
pub fn end(app: &AppHandle) {
    let ids: Vec<String> = VIEWS.with_borrow(|views| views.keys().cloned().collect());
    for id in ids {
        close(app, &id);
    }
}

fn detach(app: &AppHandle, id: &str, title: &str) -> Result<(), String> {
    let already = with_view(id, |view| Ok(view.window.clone()))?;
    if let Some(window) = already {
        return window.set_focus().map_err(told);
    }
    let window = tauri::window::WindowBuilder::new(app, format!("page-{id}"))
        .title(title.chars().take(80).collect::<String>())
        .inner_size(1100.0, 780.0)
        .min_inner_size(420.0, 480.0)
        .build()
        .map_err(told)?;
    with_view(id, |view| {
        platform::reparent(&view.web, &window)?;
        view.window = Some(window.clone());
        view.shown = false;
        cover(&view.web, &window)?;
        view.web.set_visible(true).map_err(told)
    })?;
    let (own, name, inside) = (app.clone(), id.to_owned(), window.clone());
    window.on_window_event(move |event| match event {
        tauri::WindowEvent::Resized(_) | tauri::WindowEvent::ScaleFactorChanged { .. } => {
            let _ = with_view(&name, |view| cover(&view.web, &inside));
        }
        tauri::WindowEvent::CloseRequested { api, .. } => {
            // Closing the window puts the page back; its place in the main window decides the rest.
            api.prevent_close();
            let _ = attach(&own, &name, None);
        }
        _ => {}
    });
    Ok(())
}

/// Makes a page as large as the window it is alone in.
fn cover(web: &WebView, window: &tauri::Window) -> Result<(), String> {
    let scale = window.scale_factor().map_err(told)?;
    let size = window.inner_size().map_err(told)?.to_logical::<f64>(scale);
    let height = size.height - platform::top(window);
    place(
        web,
        window,
        Bounds {
            x: 0.0,
            y: 0.0,
            width: size.width,
            height,
        },
    )
}

/// Puts a page over a part of the window, counted as our own page counts: from below the title bar.
fn place(web: &WebView, window: &tauri::Window, bounds: Bounds) -> Result<(), String> {
    let y = bounds.y + platform::top(window);
    web.set_bounds(Bounds { y, ..bounds }.into()).map_err(told)
}

fn attach(app: &AppHandle, id: &str, bounds: Option<Bounds>) -> Result<(), String> {
    let main = app.get_window(MAIN).ok_or("the main window is gone")?;
    let window = with_view(id, |view| {
        let Some(window) = view.window.take() else {
            return Ok(None);
        };
        platform::reparent(&view.web, &main)?;
        view.bounds = bounds.unwrap_or(view.bounds);
        place(&view.web, &main, view.bounds)?;
        // Shown again by the web UI when its page is the one that is looked at.
        view.shown = bounds.is_some();
        view.web.set_visible(view.shown).map_err(told)?;
        Ok(Some(window))
    })?;
    if let Some(window) = window {
        let _ = window.destroy();
        let detail = serde_json::json!({ "type": "attached", "id": id });
        window::tell_page(app, "web-view", &detail);
    }
    Ok(())
}

/// Tells the server, on a thread of its own: the main thread waits for nobody.
fn report(app: &AppHandle, id: &str, state: &'static str, detail: &str) {
    let line = app.state::<Line>().inner().clone();
    let path = format!("/web-views/{id}/state");
    let state = serde_json::json!({ "state": state, "detail": detail.chars().take(500).collect::<String>() });
    std::thread::spawn(move || {
        if let Err(error) = line.post(&path, &state) {
            eprintln!("cannot tell the server about a page: {error}");
        }
    });
}

// ---------------------------------------------------------------- looking at the page

/// Looks at the page every few seconds while it is open, and tells the server when what it shows has
/// changed.
fn watch(app: AppHandle, line: Line, about: Told) {
    std::thread::spawn(move || {
        let path = format!("/web-views/{}/reading", about.id);
        let every = Duration::from_secs(about.reading_every_seconds.clamp(2, 60));
        let mut last = String::new();
        let mut said_for = None;
        loop {
            std::thread::sleep(every);
            let waiting = waits_since(&app, &about.id);
            if waiting != said_for && waiting.is_some_and(|since| since.elapsed() > ARRIVES_WITHIN) {
                said_for = waiting;
                let detail = serde_json::json!({
                    "type": "state", "id": about.id, "loading": false, "address": "", "failed": true,
                });
                window::tell_page(&app, "web-view", &detail);
            }
            match look(&app, &about) {
                Ok(Some(seen)) if seen != last => {
                    if let Ok(value) = serde_json::from_str::<serde_json::Value>(&seen) {
                        if line.post(&path, &value).is_ok() {
                            last = seen;
                        }
                    }
                }
                Ok(_) => {}
                Err(_) => return, // it was closed
            }
        }
    });
}

/// Since when nothing of the site has come; none when something has, or the page is closed.
fn waits_since(app: &AppHandle, id: &str) -> Option<Instant> {
    let id = id.to_owned();
    on_main(app, move |_| {
        with_view(&id, |view| {
            Ok((!view.arrived.load(Ordering::Relaxed)).then_some(view.asked))
        })
    })
    .unwrap_or_default()
}

/// None: the page did not answer in time, which it does not have to.
fn look(app: &AppHandle, about: &Told) -> Result<Option<String>, String> {
    let (tell, hear) = mpsc::channel::<String>();
    let (id, script) = (about.id.clone(), about.reading_script.clone());
    on_main(app, move |_| {
        with_view(&id, |view| {
            view.web
                .evaluate_script_with_callback(&script, move |said| {
                    let _ = tell.send(said);
                })
                .map_err(told)
        })
    })?;
    if platform::ASKS_WHETHER_CLOSED {
        on_main(app, |_| {
            popup::sweep();
            Ok(())
        })?;
    }
    // The answer is JSON in a JSON string: the script returns text.
    Ok(hear
        .recv_timeout(Duration::from_secs(3))
        .ok()
        .and_then(|said| serde_json::from_str::<String>(&said).ok()))
}

// ---------------------------------------------------------------- data of removed accounts

/// Deletes the data stores of accounts that were removed. Called after a start, when none is open.
pub fn tidy(app: &AppHandle) {
    let line = app.state::<Line>().inner().clone();
    let Ok(profiles) = line.get::<Vec<String>>("/web-views/cleared") else {
        return;
    };
    for profile in profiles {
        let (Ok(bytes), own) = (profile_bytes(&profile), app.clone()) else {
            continue;
        };
        let name = profile.clone();
        let gone = on_main(app, move |_| platform::forget(&own, &name, bytes));
        match gone {
            Ok(()) => {
                let _ = line.delete(&format!("/web-views/cleared/{profile}"));
            }
            Err(error) => eprintln!("cannot delete the data of a removed account: {error}"),
        }
    }
}

/// The 16 bytes behind the 32 digits a data store is named with.
fn profile_bytes(profile: &str) -> Result<[u8; 16], String> {
    let mut bytes = [0u8; 16];
    if profile.len() != 32 {
        return Err("not a profile".into());
    }
    for (index, byte) in bytes.iter_mut().enumerate() {
        *byte = u8::from_str_radix(profile.get(index * 2..index * 2 + 2).ok_or("not a profile")?, 16).map_err(told)?;
    }
    Ok(bytes)
}

/// The folder of a view's data, on systems that keep it in folders.
#[cfg(not(target_os = "macos"))]
fn data_folder(app: &AppHandle, profile: &str) -> Result<PathBuf, String> {
    profile_bytes(profile)?;
    Ok(app
        .path()
        .app_local_data_dir()
        .map_err(told)?
        .join("pages")
        .join(profile))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_and_profiles_are_what_they_seem() {
        assert!(clean("01a2b7cf-1b5a-744a-8a92-86e64661221f").is_ok());
        assert!(clean("../../setup-token").is_err());
        assert_eq!(profile_bytes("000102030405060708090a0b0c0d0eff").unwrap()[15], 255);
        assert!(profile_bytes("../../../../../../../../etc/pass").is_err());
        assert!(profile_bytes("短").is_err());
    }

    #[test]
    fn a_page_with_a_proxy_opens_only_where_it_was_measured() {
        assert!(!may_open(true, false));
        assert!(may_open(true, true) && may_open(false, false) && may_open(false, true));
        assert_eq!(platform::HOLDS_THE_PROXY, !cfg!(windows));
    }

    #[test]
    fn only_a_clear_answer_counts_as_no_webrtc() {
        assert!(has_no_webrtc("\"undefined\""));
        for other in ["\"function\"", "\"object\"", "", "null", "undefined", "{}"] {
            assert!(!has_no_webrtc(other), "{other}");
        }
    }

    /// The first rule. Tauri puts its objects and a message channel into every page it makes, and the web
    /// view library does so as soon as somebody wants to hear from one. What a page really sees was looked
    /// at from inside, on macOS; this keeps it so.
    #[test]
    fn an_official_page_gets_nothing_of_ours() {
        let own_words = include_str!("mod.rs").split("#[cfg(test)]").next().unwrap();
        let sources = [
            own_words,
            include_str!("popup.rs"),
            include_str!("macos.rs"),
            include_str!("windows.rs"),
            include_str!("linux.rs"),
        ];
        let ways_in = [
            "ipc_handler",
            "initialization_script",
            "custom_protocol",
            "WebviewBuilder",
            "WebviewWindowBuilder",
            "add_child",
        ];
        for source in sources {
            for way in ways_in {
                assert!(!source.contains(way), "{way}");
            }
        }
    }

    #[test]
    fn codes_in_addresses_are_not_passed_on() {
        assert_eq!(without_query("https://x.test/cb?code=secret#y"), "https://x.test/cb");
    }

    #[test]
    fn degenerate_and_identical_bounds_are_filtered() {
        let ok = Bounds {
            x: 100.0,
            y: 40.0,
            width: 900.0,
            height: 600.0,
        };
        let tiny = Bounds {
            x: 0.0,
            y: 0.0,
            width: 0.0,
            height: 0.0,
        };
        assert!(bounds_valid(ok));
        assert!(!bounds_valid(tiny));
        assert!(bounds_same(
            ok,
            Bounds {
                x: 100.2,
                y: 40.1,
                width: 900.0,
                height: 599.8
            }
        ));
        assert!(!bounds_same(ok, Bounds { width: 920.0, ..ok }));
    }
}
