//! Linux (WebKitGTK).
//!
//! The page is put into the container Tauri keeps for the web views of a window, so it works with
//! X11 and Wayland alike. WebKitGTK is given the relay as a custom proxy; it asks for the password
//! through a signal when the relay wants one.

use gtk::glib::translate::{ToGlibPtr, ToGlibPtrMut};
use tauri::AppHandle;
use webkit2gtk::{AuthenticationRequestExt, Credential, CredentialPersistence, WebViewExt};
use wry::{
    NewWindowOpener, ProxyConfig, ProxyEndpoint, WebContext, WebView, WebViewBuilder, WebViewBuilderExtUnix,
    WebViewExtUnix,
};

use super::{data_folder, told, Relay, Told};
use gtk::prelude::*;

/// WebKitGTK follows the system; its own settings for both are not reachable from here.
pub const LOCALE: bool = false;
pub const TIMEZONE: bool = false;

pub fn available() -> bool {
    true
}

/// Whether it was measured here that nothing of a page gets past its proxy. Until then a page with a proxy is
/// not opened in our window: WebKitGTK is not told anything about WebRTC yet, which would go beside the proxy.
pub const HOLDS_THE_PROXY: bool = false;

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
    then(set_up(web, about));
}

fn set_up(web: &webkit2gtk::WebView, about: &Told) -> Result<(), String> {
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
                webkit2gtk::ffi::webkit_authentication_request_authenticate(
                    request.to_glib_none().0,
                    credential.to_glib_none_mut().0,
                );
            }
            true
        });
    }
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
