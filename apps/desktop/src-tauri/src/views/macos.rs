//! macOS (WKWebView), from macOS 14 on: before that WebKit has neither data stores by name nor a
//! proxy per view, and the page opens in the installed browser instead.
//!
//! WebKit takes a user name and a password for a proxy, but the web view library does not pass them on. So
//! the proxy is set here, after the view exists and before anything is loaded, which WebKit applies to the
//! first request already (tried on macOS 27).
//!
//! A proxy alone does not hold everything (measured on macOS 27.3): WebRTC sends UDP beside it, which
//! shows a site the real address, and requests to this computer and its network go there directly. The
//! first is switched off for pages with a proxy, the second is blocked for all of them.

use std::cell::{Cell, RefCell};
use std::ffi::{c_char, CString};

use objc2::rc::Retained;
use objc2::runtime::{AnyObject, NSObject};
use objc2::{msg_send, sel};
use objc2_foundation::{ns_string, NSArray, NSError, NSObjectNSKeyValueCoding, NSString};
use objc2_web_kit::{WKContentRuleList, WKContentRuleListStore, WKPreferences, WKWebView};
use tauri::AppHandle;
use wry::{
    NewWindowOpener, WebContext, WebView, WebViewBuilder, WebViewBuilderExtDarwin, WebViewBuilderExtMacos,
    WebViewExtMacOS,
};

use super::{own_network, profile_bytes, told, Relay, Told};

/// WKWebView follows the computer; there is no setting per view. The interface says so.
pub const LOCALE: bool = false;
pub const TIMEZONE: bool = false;

pub fn available() -> bool {
    objc2::available!(macos = 14.0)
}

/// Measured on macOS 27.3: with what `prepare` does, no packet and no request goes beside the proxy.
pub const HOLDS_THE_PROXY: bool = true;

/// The part of a window behind its title bar: bounds are counted from below it.
pub fn top(window: &tauri::Window) -> f64 {
    let Ok(native) = window.ns_window() else { return 0.0 };
    // SAFETY: on the main thread, and the window is alive as long as `window` is.
    let native: &objc2_app_kit::NSWindow = unsafe { &*native.cast() };
    let layout = native.contentLayoutRect();
    let height = native.contentView().map_or(0.0, |view| view.frame().size.height);
    (height - layout.origin.y - layout.size.height).max(0.0)
}

pub fn data(_app: &AppHandle, _about: &Told) -> Result<Option<WebContext>, String> {
    Ok(None) // named data stores, see `configure`
}

pub fn configure<'a>(builder: WebViewBuilder<'a>, about: &Told) -> Result<WebViewBuilder<'a>, String> {
    Ok(builder
        .with_data_store_identifier(profile_bytes(&about.data_key)?)
        .with_accept_first_mouse(true))
}

pub fn build(builder: WebViewBuilder<'_>, window: &tauri::Window) -> Result<WebView, String> {
    builder.build_as_child(window).map_err(told)
}

/// `then` is called on this thread when nothing can get past the proxy any more, or with why it could.
pub fn prepare(web: &WKWebView, about: &Told, then: impl FnOnce(Result<(), String>) + 'static) {
    // SAFETY: on the main thread. A configuration that is read back is a copy, but it holds the same data
    // store, preferences and content controller as the view.
    let configuration = unsafe { web.configuration() };
    if let Some(relay) = &about.relay {
        let held = proxy_configuration(relay).and_then(|proxy| {
            let proxies = NSArray::from_retained_slice(&[proxy]);
            // SAFETY: `proxyConfigurations` takes an array of `nw_proxy_config_t`.
            unsafe {
                let store = configuration.websiteDataStore();
                store.setValue_forKey(Some(&proxies), ns_string!("proxyConfigurations"));
                without_webrtc(&configuration.preferences())
            }
        });
        if let Err(error) = held {
            then(Err(error));
            return;
        }
    }
    // SAFETY: as above.
    let controller = unsafe { configuration.userContentController() };
    with_own_network_blocked(move |rules| {
        then(rules.map(|rules| {
            // SAFETY: on the main thread, where WebKit calls back.
            unsafe { controller.addContentRuleList(&rules) };
        }));
    });
}

/// WebKit has no public switch for it. Should this one go away, a page with a proxy is not opened here.
fn without_webrtc(preferences: &WKPreferences) -> Result<(), String> {
    let there: bool = unsafe { msg_send![preferences, respondsToSelector: sel!(_setPeerConnectionEnabled:)] };
    if !there {
        return Err("this version of macOS cannot keep WebRTC behind the proxy".to_owned());
    }
    // SAFETY: the method is there and takes a BOOL.
    unsafe {
        let _: () = msg_send![preferences, _setPeerConnectionEnabled: false];
    }
    Ok(())
}

thread_local! {
    static BLOCKED: RefCell<Option<Retained<WKContentRuleList>>> = const { RefCell::new(None) };
}

fn with_own_network_blocked(then: impl FnOnce(Result<Retained<WKContentRuleList>, String>) + 'static) {
    if let Some(rules) = BLOCKED.with_borrow(Clone::clone) {
        then(Ok(rules));
        return;
    }
    let then = RefCell::new(Some(then));
    let done = block2::RcBlock::new(move |rules: *mut WKContentRuleList, error: *mut NSError| {
        let Some(then) = then.borrow_mut().take() else { return };
        // SAFETY: WebKit gives one of the two, alive for this call.
        let rules = unsafe { Retained::retain(rules) };
        then(match rules {
            Some(rules) => {
                BLOCKED.set(Some(rules.clone()));
                Ok(rules)
            }
            None => {
                let why = unsafe { error.as_ref() }.map(|error| error.localizedDescription().to_string());
                Err(format!(
                    "the local network cannot be closed off: {}",
                    why.unwrap_or_default()
                ))
            }
        });
    });
    let mtm = objc2_foundation::MainThreadMarker::new().expect("web views belong to the main thread");
    // SAFETY: on the main thread, with a block that takes what WebKit gives it.
    unsafe {
        let store = WKContentRuleListStore::defaultStore(mtm).expect("WebKit has a store for block lists");
        store.compileContentRuleListForIdentifier_encodedContentRuleList_completionHandler(
            Some(ns_string!("thingprism-own-network")),
            Some(&NSString::from_str(&own_network::block_list())),
            Some(&done),
        );
    }
}

/// The answer to a script, as JSON, from a view that may still be empty. WebKit is asked directly: the web view
/// library keeps scripts back until something was loaded, and then loses the answer. Only text is answered.
pub fn ask(web: &WebView, script: &str, then: impl FnOnce(String) + Send + 'static) -> Result<(), String> {
    let then = Cell::new(Some(then));
    let answered = block2::RcBlock::new(move |value: *mut AnyObject, _error: *mut NSError| {
        // SAFETY: WebKit gives an object or none, alive for this call.
        let text = unsafe { value.as_ref() }.and_then(|value| value.downcast_ref::<NSString>());
        let said = text.map_or_else(String::new, |text| {
            serde_json::Value::from(text.to_string()).to_string()
        });
        if let Some(then) = then.take() {
            then(said);
        }
    });
    // SAFETY: on the main thread, with a block that takes what WebKit gives it.
    unsafe {
        web.webview()
            .evaluateJavaScript_completionHandler(&NSString::from_str(script), Some(&answered));
    }
    Ok(())
}

/// The web view library does not pass on that a page has closed itself.
pub const ASKS_WHETHER_CLOSED: bool = true;

/// A window the page opened has its opener's data and way out: both are in the configuration WebKit
/// hands over.
pub fn related<'a>(builder: WebViewBuilder<'a>, opener: &NewWindowOpener) -> WebViewBuilder<'a> {
    builder.with_webview_configuration(opener.target_configuration.clone())
}

pub fn native(web: &WebView) -> Retained<WKWebView> {
    Retained::into_super(web.webview())
}

pub fn when_it_closes(_web: &WebView, _window: &tauri::Window) {}

pub fn reparent(web: &WebView, window: &tauri::Window) -> Result<(), String> {
    let window = window.ns_window().map_err(told)?;
    web.reparent(window.cast()).map_err(told)
}

pub fn forget(_app: &AppHandle, _profile: &str, bytes: [u8; 16]) -> Result<(), String> {
    use objc2_foundation::{MainThreadMarker, NSUUID};
    use objc2_web_kit::WKWebsiteDataStore;

    let mtm = MainThreadMarker::new().ok_or("not on the main thread")?;
    if !available() {
        return Ok(());
    }
    let done = block2::RcBlock::new(|error: *mut NSError| {
        if !error.is_null() {
            eprintln!("the data of a removed account could not be deleted");
        }
    });
    // SAFETY: on the main thread, with a block that takes what WebKit gives it.
    unsafe {
        WKWebsiteDataStore::removeDataStoreForIdentifier_completionHandler(&NSUUID::from_bytes(bytes), &done, mtm);
    }
    Ok(())
}

#[link(name = "Network", kind = "framework")]
unsafe extern "C" {
    fn nw_endpoint_create_host(host: *const c_char, port: *const c_char) -> *mut NSObject;
    fn nw_proxy_config_create_http_connect(endpoint: *mut NSObject, tls: *mut NSObject) -> *mut NSObject;
    fn nw_proxy_config_set_username_and_password(
        config: *mut NSObject,
        username: *const c_char,
        password: *const c_char,
    );
}

fn proxy_configuration(relay: &Relay) -> Result<Retained<NSObject>, String> {
    let text = |value: &str| CString::new(value).map_err(told);
    let (host, port) = (text(&relay.host)?, text(&relay.port.to_string())?);
    // SAFETY: the strings live until the calls return; both functions give an object we own.
    unsafe {
        let endpoint = Retained::from_raw(nw_endpoint_create_host(host.as_ptr(), port.as_ptr()))
            .ok_or("the relay's address was not accepted")?;
        let config = nw_proxy_config_create_http_connect(Retained::as_ptr(&endpoint).cast_mut(), std::ptr::null_mut());
        let config = Retained::from_raw(config).ok_or("the relay was not accepted")?;
        if let (Some(user), Some(password)) = (&relay.username, &relay.password) {
            let (user, password) = (text(user)?, text(password)?);
            nw_proxy_config_set_username_and_password(
                Retained::as_ptr(&config).cast_mut(),
                user.as_ptr(),
                password.as_ptr(),
            );
        }
        Ok(config)
    }
}
