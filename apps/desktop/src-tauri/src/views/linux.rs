//! Linux (WebKitGTK).
//!
//! The page is put into the container Tauri keeps for the web views of a window, so it works with
//! X11 and Wayland alike. WebKitGTK is given the relay as a custom proxy; it asks for the password
//! through a signal when the relay wants one.

use std::ffi::c_void;

use gtk::glib::translate::{from_glib_full, ToGlibPtr, ToGlibPtrMut};
use javascriptcore::ValueExt;
use tauri::AppHandle;
use webkit2gtk::ffi;
use webkit2gtk::{AuthenticationRequestExt, Credential, CredentialPersistence, SettingsExt, WebViewExt};
use wry::{
    NewWindowOpener, ProxyConfig, ProxyEndpoint, WebContext, WebView, WebViewBuilder, WebViewBuilderExtUnix,
    WebViewExtUnix,
};

use super::{data_folder, own_network, told, Relay, Told};
use gtk::prelude::*;

/// WebKitGTK follows the system; its own settings for both are not reachable from here.
pub const LOCALE: bool = false;
pub const TIMEZONE: bool = false;

pub fn available() -> bool {
    true
}

/// Measured with WebKitGTK 2.50.6 of Debian 12: with what `prepare` does, no packet and no request goes beside
/// the proxy. That build has no WebRTC at all, and another one may; so every page is asked (`without_webrtc`).
pub const HOLDS_THE_PROXY: bool = true;

pub fn data(app: &AppHandle, about: &Told) -> Result<Option<WebContext>, String> {
    let folder = data_folder(app, &about.data_key)?;
    std::fs::create_dir_all(&folder).map_err(told)?;
    Ok(Some(WebContext::new(Some(folder))))
}

pub fn configure<'a>(builder: WebViewBuilder<'a>, about: &Told) -> Result<WebViewBuilder<'a>, String> {
    Ok(match &about.relay {
        Some(relay) => builder.with_proxy_config(ProxyConfig::Http(ProxyEndpoint {
            host: relay.host.clone(),
            port: relay.port.to_string(),
        })),
        None => builder,
    })
}

pub fn build(builder: WebViewBuilder<'_>, window: &tauri::Window) -> Result<WebView, String> {
    builder.build_gtk(&container(window)?).map_err(told)
}

/// Bounds are counted from the same corner as the page's.
pub fn top(_window: &tauri::Window) -> f64 {
    0.0
}

/// `then` is called on this thread when nothing can get past the proxy any more, or with why it could.
pub fn prepare(web: &webkit2gtk::WebView, about: &Told, then: impl FnOnce(Result<(), String>) + 'static) {
    if let Err(error) = set_up(web, about) {
        then(Err(error));
        return;
    }
    let Some(manager) = web.user_content_manager() else {
        then(Err("this page cannot be kept out of the local network".to_owned()));
        return;
    };
    block_own_network(manager, Box::new(then));
}

type Then = Box<dyn FnOnce(Result<(), String>)>;

/// The bindings leave these functions of WebKit out, so they are called as they are.
fn block_own_network(manager: webkit2gtk::UserContentManager, then: Then) {
    unsafe extern "C" fn saved(
        store: *mut gtk::glib::gobject_ffi::GObject,
        result: *mut gtk::gio::ffi::GAsyncResult,
        waiting: *mut c_void,
    ) {
        // SAFETY: `waiting` is the box from below, given back exactly once, on the thread it came from.
        let (manager, then) = *unsafe { Box::from_raw(waiting.cast::<(webkit2gtk::UserContentManager, Then)>()) };
        let mut error = std::ptr::null_mut();
        // SAFETY: both come from WebKit for this call; the filter and the error are ours afterwards.
        let held = unsafe {
            let store: *mut ffi::WebKitUserContentFilterStore = store.cast();
            let filter = ffi::webkit_user_content_filter_store_save_finish(store, result, &mut error);
            if filter.is_null() {
                let error: gtk::glib::Error = from_glib_full(error);
                Err(format!("the local network cannot be closed off: {error}"))
            } else {
                ffi::webkit_user_content_manager_add_filter(manager.to_glib_none().0, filter);
                ffi::webkit_user_content_filter_unref(filter);
                Ok(())
            }
        };
        then(held);
    }

    let folder = std::env::temp_dir().join(format!("thingprism-filters-{}", std::process::id()));
    let folder = folder.to_string_lossy().into_owned();
    let rules = gtk::glib::Bytes::from_owned(own_network::block_list().into_bytes());
    let waiting = Box::into_raw(Box::new((manager, then)));
    // SAFETY: WebKit copies the strings and keeps the store until it has called `saved`.
    unsafe {
        let store = ffi::webkit_user_content_filter_store_new(folder.to_glib_none().0);
        ffi::webkit_user_content_filter_store_save(
            store,
            "own-network".to_glib_none().0,
            rules.to_glib_none().0,
            std::ptr::null_mut(),
            Some(saved),
            waiting.cast(),
        );
        gtk::glib::gobject_ffi::g_object_unref(store.cast());
    }
}

fn set_up(web: &webkit2gtk::WebView, about: &Told) -> Result<(), String> {
    if about.relay.is_some() {
        // It would send UDP beside the proxy.
        let settings = WebViewExt::settings(web).ok_or("this page has no settings")?;
        settings.set_enable_webrtc(false);
    }
    if let Some(Relay {
        port,
        username: Some(user),
        password: Some(password),
        ..
    }) = about.relay.clone()
    {
        web.connect_authenticate(move |_, request| {
            // Only for our relay: a site that asks for a password is the user's own business.
            if !request.is_for_proxy() || request.port() != u32::from(port) || request.is_retry() {
                return false;
            }
            let mut credential = Credential::new(&user, &password, CredentialPersistence::ForSession);
            // SAFETY: both objects live through the call, and WebKit copies the credential. The bindings
            // leave this function out.
            unsafe {
                ffi::webkit_authentication_request_authenticate(
                    request.to_glib_none().0,
                    credential.to_glib_none_mut().0,
                );
            }
            true
        });
    }
    Ok(())
}

/// The answer to a script, as JSON, from a view that may still be empty. WebKit is asked directly: the web view
/// library keeps scripts back until something was loaded, and then loses the answer. (The newer call for it
/// needs WebKitGTK 2.40.)
#[allow(deprecated)]
pub fn ask(web: &WebView, script: &str, then: impl FnOnce(String) + Send + 'static) -> Result<(), String> {
    web.webview()
        .run_javascript(script, gtk::gio::Cancellable::NONE, move |result| {
            let said = result
                .ok()
                .and_then(|result| result.js_value())
                .and_then(|value| value.to_json(0));
            then(said.map(|said| said.to_string()).unwrap_or_default());
        });
    Ok(())
}

/// WebKitGTK tells when a page closes itself.
pub const ASKS_WHETHER_CLOSED: bool = false;

/// A window the page opened has its opener's data and way out: WebKit takes them from the opener.
pub fn related<'a>(builder: WebViewBuilder<'a>, opener: &NewWindowOpener) -> WebViewBuilder<'a> {
    builder.with_related_view(opener.webview.clone())
}

pub fn native(web: &WebView) -> webkit2gtk::WebView {
    web.webview()
}

pub fn when_it_closes(web: &WebView, window: &tauri::Window) {
    let window = window.clone();
    web.webview().connect_close(move |_| {
        let _ = window.destroy();
    });
}

pub fn reparent(web: &WebView, window: &tauri::Window) -> Result<(), String> {
    web.reparent(&container(window)?).map_err(told)
}

pub fn forget(app: &AppHandle, profile: &str, _bytes: [u8; 16]) -> Result<(), String> {
    match std::fs::remove_dir_all(data_folder(app, profile)?) {
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => Err(told(error)),
        _ => Ok(()),
    }
}

/// The container that puts every web view at its place. A box would stack them.
fn container(window: &tauri::Window) -> Result<gtk::Fixed, String> {
    fn find(widget: gtk::Widget) -> Option<gtk::Fixed> {
        match widget.downcast::<gtk::Fixed>() {
            Ok(fixed) => Some(fixed),
            Err(other) => other
                .downcast::<gtk::Container>()
                .ok()
                .and_then(|inside| inside.children().into_iter().find_map(find)),
        }
    }
    let room = window.default_vbox().map_err(told)?;
    find(room.upcast()).ok_or_else(|| "this window has no place for a page".to_owned())
}
