//! Windows (WebView2).
//!
//! Every account has a data folder of its own, and with it a browser process of its own: proxy and
//! language are settings of that process. The relay's password is given when WebView2 asks for it.
//! The time zone is set through the debugging protocol WebView2 documents for exactly such calls; it
//! holds for the view, whatever page is in it.

use tauri::AppHandle;
use webview2_com::Microsoft::Web::WebView2::Win32::{
    ICoreWebView2, ICoreWebView2BasicAuthenticationResponse, ICoreWebView2_10,
};
use webview2_com::{
    BasicAuthenticationRequestedEventHandler, CallDevToolsProtocolMethodCompletedHandler,
    WindowCloseRequestedEventHandler,
};
use windows::core::{Interface, HSTRING};
use wry::{NewWindowOpener, WebContext, WebView, WebViewBuilder, WebViewBuilderExtWindows, WebViewExtWindows};

use super::{data_folder, told, Relay, Told};

pub const LOCALE: bool = true;
pub const TIMEZONE: bool = true;

/// What the library passes by default; giving arguments of our own replaces it.
const DEFAULTS: &str = "--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection";

pub fn available() -> bool {
    true
}

/// Whether it was measured here that nothing of a page gets past its proxy. Until then a page with a proxy is
/// not opened in our window: WebRTC is told to stay behind the proxy, but nobody has counted what goes beside it on this system.
pub const HOLDS_THE_PROXY: bool = false;

pub fn data(app: &AppHandle, about: &Told) -> Result<Option<WebContext>, String> {
    let folder = data_folder(app, &about.data_key)?;
    std::fs::create_dir_all(&folder).map_err(told)?;
    Ok(Some(WebContext::new(Some(folder))))
}

pub fn configure<'a>(builder: WebViewBuilder<'a>, about: &Told) -> Result<WebViewBuilder<'a>, String> {
    let mut arguments = DEFAULTS.to_owned();
    if let Some(relay) = &about.relay {
        // The name matters: `--force-webrtc-ip-handling-policy` is accepted and does nothing (measured with
        // Chrome 159 on macOS: 3 packets beside the proxy, none with this one).
        arguments.push_str(&format!(
            " --proxy-server=http://{}:{} --proxy-bypass-list=<-loopback> \
             --webrtc-ip-handling-policy=disable_non_proxied_udp",
            relay.host, relay.port
        ));
    }
    if let Some(locale) = about.locale.as_deref().filter(|locale| is_locale(locale)) {
        arguments.push_str(&format!(" --lang={locale}"));
    }
    Ok(builder.with_additional_browser_args(arguments))
}

/// It becomes part of a command line.
fn is_locale(text: &str) -> bool {
    text.len() <= 20 && text.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
}

pub fn build(builder: WebViewBuilder<'_>, window: &tauri::Window) -> Result<WebView, String> {
    builder.build_as_child(window).map_err(told)
}

/// Bounds are counted from the same corner as the page's.
pub fn top(_window: &tauri::Window) -> f64 {
    0.0
}

/// `then` is called on this thread when nothing can get past the proxy any more, or with why it could.
pub fn prepare(web: &ICoreWebView2, about: &Told, then: impl FnOnce(Result<(), String>) + 'static) {
    then(set_up(web, about));
}

fn set_up(view: &ICoreWebView2, about: &Told) -> Result<(), String> {
    if let Some(Relay {
        port,
        username: Some(user),
        password: Some(password),
        ..
    }) = about.relay.clone()
    {
        let ours = format!("127.0.0.1:{port}");
        let answer = BasicAuthenticationRequestedEventHandler::create(Box::new(move |_, asked| {
            let Some(asked) = asked else { return Ok(()) };
            // SAFETY: WebView2 calls this on the thread the view belongs to, with objects of its own.
            unsafe {
                let mut address = windows::core::PWSTR::null();
                asked.Uri(&mut address)?;
                let address = webview2_com::take_pwstr(address);
                if !address.contains(&ours) {
                    return Ok(()); // a site that asks for a password is the user's own business
                }
                let response: ICoreWebView2BasicAuthenticationResponse = asked.Response()?;
                response.SetUserName(&HSTRING::from(user.as_str()))?;
                response.SetPassword(&HSTRING::from(password.as_str()))
            }
        }));
        let mut token = 0;
        // SAFETY: as above; the handler lives as long as the view.
        unsafe {
            view.cast::<ICoreWebView2_10>()
                .and_then(|view| view.add_BasicAuthenticationRequested(&answer, &mut token))
                .map_err(|_| "this WebView2 is too old: update Microsoft Edge".to_owned())?;
        }
    }
    if let Some(zone) = about.timezone.as_deref() {
        let parameters = serde_json::json!({ "timezoneId": zone }).to_string();
        let done = CallDevToolsProtocolMethodCompletedHandler::create(Box::new(|result, _| {
            if let Err(error) = result {
                eprintln!("the time zone of a page was not set: {error}");
            }
            Ok(())
        }));
        // SAFETY: on the view's thread, before anything is loaded.
        unsafe {
            view.CallDevToolsProtocolMethod(
                &HSTRING::from("Emulation.setTimezoneOverride"),
                &HSTRING::from(parameters),
                &done,
            )
            .map_err(told)?;
        }
    }
    Ok(())
}

/// The answer to a script, as JSON, from a view that may still be empty.
pub fn ask(web: &WebView, script: &str, then: impl FnOnce(String) + Send + 'static) -> Result<(), String> {
    let then = std::sync::Mutex::new(Some(then));
    web.evaluate_script_with_callback(script, move |said| {
        if let Some(then) = then.lock().unwrap().take() {
            then(said);
        }
    })
    .map_err(told)
}

/// WebView2 tells when a page closes itself.
pub const ASKS_WHETHER_CLOSED: bool = false;

/// A window the page opened has its opener's data and way out: both belong to the environment.
pub fn related<'a>(builder: WebViewBuilder<'a>, opener: &NewWindowOpener) -> WebViewBuilder<'a> {
    builder.with_environment(opener.environment.clone())
}

pub fn native(web: &WebView) -> ICoreWebView2 {
    web.webview()
}

pub fn when_it_closes(web: &WebView, window: &tauri::Window) {
    let window = window.clone();
    let handler = WindowCloseRequestedEventHandler::create(Box::new(move |_, _| {
        let _ = window.destroy();
        Ok(())
    }));
    let mut token = 0;
    // SAFETY: on the view's thread; the handler lives as long as the view.
    let _ = unsafe { web.webview().add_WindowCloseRequested(&handler, &mut token) };
}

pub fn reparent(web: &WebView, window: &tauri::Window) -> Result<(), String> {
    web.reparent(window.hwnd().map_err(told)?.0 as isize).map_err(told)
}

pub fn forget(app: &AppHandle, profile: &str, _bytes: [u8; 16]) -> Result<(), String> {
    match std::fs::remove_dir_all(data_folder(app, profile)?) {
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => Err(told(error)),
        _ => Ok(()),
    }
}
