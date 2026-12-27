//! macOS: `UNUserNotificationCenter`, the API of macOS 10.14 and later.
//!
//! Tried with macOS 27.3 on Apple silicon: a bundle with an ad-hoc signature, like our builds, may send
//! notifications, and what the user has allowed survives an update with another ad-hoc signature. A
//! bundle without a signature of its own, or one that runs from a temporary folder, is refused with
//! `UNErrorDomain` 1 before anybody is asked. There the settings say that the notification center is not
//! supported, which is how `permission` tells it from "not asked yet".

use std::sync::mpsc::{channel, Sender};
use std::sync::Mutex;
use std::time::Duration;

use block2::{DynBlock, RcBlock};
use objc2::rc::Retained;
use objc2::runtime::{Bool, NSObject, NSObjectProtocol, ProtocolObject};
use objc2::{define_class, msg_send, AnyThread, DefinedClass};
use objc2_foundation::{NSArray, NSBundle, NSDictionary, NSError, NSString};
use objc2_user_notifications::{
    UNAuthorizationOptions, UNAuthorizationStatus, UNMutableNotificationContent, UNNotification,
    UNNotificationDefaultActionIdentifier, UNNotificationPresentationOptions, UNNotificationRequest,
    UNNotificationResponse, UNNotificationSetting, UNNotificationSettings, UNNotificationSound,
    UNUserNotificationCenter, UNUserNotificationCenterDelegate,
};

use super::{Click, Notice, OnClick, Permission};

const LINK: &str = "link";
/// The system answers at once; this is for a system that does not.
const PATIENCE: Duration = Duration::from_secs(5);

struct Ivars {
    on_click: OnClick,
}

define_class!(
    // SAFETY: NSObject has no requirements for subclasses, and this one has no `Drop`.
    #[unsafe(super(NSObject))]
    #[name = "ThingPrismNoticeDelegate"]
    #[ivars = Ivars]
    struct Delegate;

    unsafe impl NSObjectProtocol for Delegate {}

    unsafe impl UNUserNotificationCenterDelegate for Delegate {
        /// Also while ThingPrism is in front: the page sends nothing then that it shows itself.
        #[unsafe(method(userNotificationCenter:willPresentNotification:withCompletionHandler:))]
        fn will_present(
            &self,
            _center: &UNUserNotificationCenter,
            _notification: &UNNotification,
            done: &DynBlock<dyn Fn(UNNotificationPresentationOptions)>,
        ) {
            done.call((UNNotificationPresentationOptions::Banner
                | UNNotificationPresentationOptions::List
                | UNNotificationPresentationOptions::Sound,));
        }

        #[unsafe(method(userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:))]
        fn did_receive(
            &self,
            _center: &UNUserNotificationCenter,
            response: &UNNotificationResponse,
            done: &DynBlock<dyn Fn()>,
        ) {
            // SAFETY: a constant of the framework.
            let clicked = unsafe { UNNotificationDefaultActionIdentifier };
            if response.actionIdentifier().isEqualToString(clicked) {
                let request = response.notification().request();
                (self.ivars().on_click)(Click {
                    id: request.identifier().to_string(),
                    link: link_of(&request),
                });
            }
            done.call(());
        }
    }
);

fn link_of(request: &UNNotificationRequest) -> String {
    let info = request.content().userInfo();
    info.objectForKey(&NSString::from_str(LINK))
        .and_then(|value| value.downcast::<NSString>().ok())
        .map(|link| link.to_string())
        .unwrap_or_default()
}

pub struct System {
    /// The center keeps only a weak reference.
    _delegate: Option<Retained<Delegate>>,
}

// SAFETY: the delegate is never touched again from Rust; the framework calls it on threads of its own, and
// all it holds is `Send + Sync`.
unsafe impl Send for System {}
unsafe impl Sync for System {}

impl System {
    /// Must be called before the app has finished launching, or a click that started it is lost.
    pub fn new(_app_id: &str, _name: &str, on_click: OnClick) -> Self {
        let Some(center) = center() else {
            return Self { _delegate: None };
        };
        let delegate = Delegate::alloc().set_ivars(Ivars { on_click });
        // SAFETY: `init` of NSObject.
        let delegate: Retained<Delegate> = unsafe { msg_send![super(delegate), init] };
        center.setDelegate(Some(ProtocolObject::from_ref(&*delegate)));
        Self {
            _delegate: Some(delegate),
        }
    }

    pub fn permission(&self) -> Permission {
        let Some(center) = center() else {
            return Permission::Refused;
        };
        let (answer, answered) = answer_once();
        let block = RcBlock::new(move |settings: std::ptr::NonNull<UNNotificationSettings>| {
            // SAFETY: the framework hands over a valid object for the time of the call.
            let settings = unsafe { settings.as_ref() };
            let supported = settings.notificationCenterSetting() != UNNotificationSetting::NotSupported;
            answer(read(settings.authorizationStatus(), supported));
        });
        center.getNotificationSettingsWithCompletionHandler(&block);
        answered.recv_timeout(PATIENCE).unwrap_or(Permission::Default)
    }

    /// Has the system ask the user, once in the life of the app. Waits for the answer.
    pub fn request(&self) -> Permission {
        let Some(center) = center() else {
            return Permission::Refused;
        };
        let (answer, answered) = answer_once();
        let block = RcBlock::new(move |_granted: Bool, _error: *mut NSError| answer(()));
        center.requestAuthorizationWithOptions_completionHandler(
            UNAuthorizationOptions::Alert | UNAuthorizationOptions::Sound | UNAuthorizationOptions::Badge,
            &block,
        );
        let _ = answered.recv();
        self.permission()
    }

    pub fn show(&self, notice: &Notice) -> Result<(), String> {
        let center = center().ok_or("not an app bundle")?;
        let content = UNMutableNotificationContent::new();
        content.setTitle(&NSString::from_str(&notice.title));
        content.setBody(&NSString::from_str(&notice.body));
        if notice.sound {
            content.setSound(Some(&UNNotificationSound::defaultSound()));
        }
        let info = NSDictionary::from_slices(&[&*NSString::from_str(LINK)], &[&*NSString::from_str(&notice.link)]);
        // SAFETY: only strings, which a property list may hold.
        unsafe { content.setUserInfo(info.cast_unchecked()) };
        let request = UNNotificationRequest::requestWithIdentifier_content_trigger(
            &NSString::from_str(&notice.id),
            &content,
            None,
        );
        let (answer, answered) = answer_once();
        let block = RcBlock::new(move |error: *mut NSError| {
            // SAFETY: null, or valid for the time of the call.
            answer(unsafe { error.as_ref() }.map(|error| format!("{} {}", error.domain(), error.code())));
        });
        center.addNotificationRequest_withCompletionHandler(&request, Some(&block));
        match answered.recv_timeout(PATIENCE) {
            Ok(None) => Ok(()),
            Ok(Some(error)) => Err(error),
            Err(_) => Err("the notification center does not answer".into()),
        }
    }

    pub fn close(&self, ids: &[String]) {
        let Some(center) = center() else { return };
        let ids: Vec<_> = ids.iter().map(|id| NSString::from_str(id)).collect();
        center.removeDeliveredNotificationsWithIdentifiers(&NSArray::from_retained_slice(&ids));
    }

    /// They stay: a click on one starts the app again and leads to its page.
    pub fn end(&self) {}
}

fn read(status: UNAuthorizationStatus, supported: bool) -> Permission {
    match status {
        UNAuthorizationStatus::NotDetermined if !supported => Permission::Refused,
        UNAuthorizationStatus::NotDetermined => Permission::Default,
        UNAuthorizationStatus::Denied => Permission::Denied,
        _ => Permission::Granted,
    }
}

/// `None` outside of an app bundle (`cargo run`), where asking for the center ends the program.
fn center() -> Option<Retained<UNUserNotificationCenter>> {
    NSBundle::mainBundle().bundleIdentifier()?;
    Some(UNUserNotificationCenter::currentNotificationCenter())
}

/// A callback for a completion handler, which may only be `Fn`, and where its answer arrives.
fn answer_once<T: Send + 'static>() -> (impl Fn(T), std::sync::mpsc::Receiver<T>) {
    let (sender, receiver) = channel();
    let sender: Mutex<Option<Sender<T>>> = Mutex::new(Some(sender));
    let answer = move |value| {
        if let Some(sender) = sender.lock().unwrap_or_else(|e| e.into_inner()).take() {
            let _ = sender.send(value);
        }
    };
    (answer, receiver)
}

/// The page of this app in the system settings.
pub fn open_settings(app_id: &str) -> Result<(), String> {
    let page = format!("x-apple.systempreferences:com.apple.Notifications-Settings.extension?id={app_id}");
    open::that_detached(page).map_err(|error| error.to_string())
}

#[link(name = "CoreGraphics", kind = "framework")]
extern "C" {
    fn CGEventSourceSecondsSinceLastEventType(state: i32, event_type: u32) -> f64;
}

/// How long nobody has touched this computer. Needs no permission: it says when, never what.
pub fn idle_seconds() -> Option<f64> {
    const COMBINED_SESSION: i32 = 0;
    const ANY_INPUT: u32 = u32::MAX;
    // SAFETY: a function without side effects that takes two numbers.
    let seconds = unsafe { CGEventSourceSecondsSinceLastEventType(COMBINED_SESSION, ANY_INPUT) };
    (seconds.is_finite() && seconds >= 0.0).then_some(seconds)
}
