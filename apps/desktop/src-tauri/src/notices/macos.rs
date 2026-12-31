//! macOS: `UNUserNotificationCenter`, the API of macOS 10.14 and later.
//!
//! Tried with macOS 27.3 on Apple silicon: a bundle with an ad-hoc signature, like our builds, may send
//! notifications, and what the user has allowed survives an update with another ad-hoc signature. A
//! bundle without a signature of its own, or one that runs from a temporary folder, is refused with
//! `UNErrorDomain` 1 before anybody is asked. There the settings say that the notification center is not
//! supported, which is how `permission` tells it from "not asked yet".
//!
//! Buttons belong to a category, and every category has to be made known before a notification names it. Ours
//! have names in them (「换成「个人」」), so they are made when they are needed. The system keeps them after the
//! app has ended, for the notifications that are still there; the set is only ever replaced as a whole.

use std::collections::VecDeque;
use std::path::Path;
use std::ptr::NonNull;
use std::sync::mpsc::{channel, Sender};
use std::sync::Mutex;
use std::time::Duration;

use block2::{DynBlock, RcBlock};
use objc2::rc::Retained;
use objc2::runtime::{Bool, NSObject, NSObjectProtocol, ProtocolObject};
use objc2::{define_class, msg_send, sel, AnyThread, DefinedClass};
use objc2_foundation::{NSArray, NSBundle, NSDictionary, NSError, NSSet, NSString, NSURL};
use objc2_user_notifications::{
    UNAuthorizationOptions, UNAuthorizationStatus, UNMutableNotificationContent, UNNotification, UNNotificationAction,
    UNNotificationActionOptions, UNNotificationAttachment, UNNotificationCategory, UNNotificationCategoryOptions,
    UNNotificationDefaultActionIdentifier, UNNotificationDismissActionIdentifier, UNNotificationInterruptionLevel,
    UNNotificationPresentationOptions, UNNotificationRequest, UNNotificationResponse, UNNotificationSetting,
    UNNotificationSettings, UNNotificationSound, UNUserNotificationCenter, UNUserNotificationCenterDelegate,
};

use super::super::pictures::Pictures;
use super::{Button, Click, Notice, OnClick, Permission};

const LINK: &str = "link";
const MATTER: &str = "matter";
const QUIET: &str = "quiet";
/// More kinds of buttons than notifications that anybody keeps.
const CATEGORIES_MOST: usize = 40;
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
            notification: &UNNotification,
            done: &DynBlock<dyn Fn(UNNotificationPresentationOptions)>,
        ) {
            let quiet = !kept(&notification.request(), QUIET).is_empty();
            done.call((if quiet {
                UNNotificationPresentationOptions::List
            } else {
                UNNotificationPresentationOptions::Banner
                    | UNNotificationPresentationOptions::List
                    | UNNotificationPresentationOptions::Sound
            },));
        }

        #[unsafe(method(userNotificationCenter:didReceiveNotificationResponse:withCompletionHandler:))]
        fn did_receive(
            &self,
            _center: &UNUserNotificationCenter,
            response: &UNNotificationResponse,
            done: &DynBlock<dyn Fn()>,
        ) {
            // SAFETY: constants of the framework.
            let (clicked, closed) = unsafe {
                (
                    UNNotificationDefaultActionIdentifier,
                    UNNotificationDismissActionIdentifier,
                )
            };
            let action = response.actionIdentifier();
            if !action.isEqualToString(closed) {
                let request = response.notification().request();
                (self.ivars().on_click)(Click {
                    id: request.identifier().to_string(),
                    link: kept(&request, LINK),
                    matter: kept(&request, MATTER),
                    button: (!action.isEqualToString(clicked)).then(|| action.to_string()),
                });
            }
            done.call(());
        }
    }
);

/// What the system has kept for us with the notification.
fn kept(request: &UNNotificationRequest, key: &str) -> String {
    let info = request.content().userInfo();
    info.objectForKey(&NSString::from_str(key))
        .and_then(|value| value.downcast::<NSString>().ok())
        .map(|text| text.to_string())
        .unwrap_or_default()
}

/// Oldest first.
type Categories = VecDeque<Retained<UNNotificationCategory>>;

pub struct System {
    /// The center keeps only a weak reference.
    _delegate: Option<Retained<Delegate>>,
    /// The macOS attachment takes the file away with it.
    pictures: Pictures,
    /// `None` until the first notification with buttons.
    categories: Mutex<Option<Categories>>,
}

// SAFETY: the delegate is never touched again from Rust; the framework calls it on threads of its own, and
// all it holds is `Send + Sync`. Categories cannot be changed once they are made.
unsafe impl Send for System {}
unsafe impl Sync for System {}

impl System {
    /// Must be called before the app has finished launching, or a click that started it is lost.
    pub fn new(_app_id: &str, _name: &str, pictures: Pictures, on_click: OnClick) -> Self {
        let made = |delegate| Self {
            _delegate: delegate,
            pictures,
            categories: Mutex::default(),
        };
        let Some(center) = center() else { return made(None) };
        let delegate = Delegate::alloc().set_ivars(Ivars { on_click });
        // SAFETY: `init` of NSObject.
        let delegate: Retained<Delegate> = unsafe { msg_send![super(delegate), init] };
        center.setDelegate(Some(ProtocolObject::from_ref(&*delegate)));
        made(Some(delegate))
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
        let wanted = UNAuthorizationOptions::Alert | UNAuthorizationOptions::Sound | UNAuthorizationOptions::Badge;
        center.requestAuthorizationWithOptions_completionHandler(wanted | for_a_trial(), &block);
        let _ = answered.recv();
        self.permission()
    }

    pub fn show(&self, notice: &Notice) -> Result<(), String> {
        let center = center().ok_or("not an app bundle")?;
        let content = UNMutableNotificationContent::new();
        content.setTitle(&NSString::from_str(&notice.title));
        content.setSubtitle(&NSString::from_str(&notice.subtitle));
        content.setBody(&NSString::from_str(&notice.body));
        content.setThreadIdentifier(&NSString::from_str(&notice.thread));
        if notice.sound && !notice.quiet {
            content.setSound(Some(&UNNotificationSound::defaultSound()));
        }
        if !notice.buttons.is_empty() {
            content.setCategoryIdentifier(&self.category(&center, &notice.buttons));
        }
        let picture = self.pictures.keep(&notice.id, &notice.picture);
        if let Some(attachment) = picture.as_deref().and_then(|path| attachment(&notice.id, path)) {
            content.setAttachments(&NSArray::from_retained_slice(&[attachment]));
        }
        // macOS 12 and later. Before that it comes up like any other.
        if notice.quiet && content.respondsToSelector(sel!(setInterruptionLevel:)) {
            content.setInterruptionLevel(UNNotificationInterruptionLevel::Passive);
        }
        let keys = [LINK, MATTER, QUIET].map(NSString::from_str);
        let quiet = if notice.quiet { "yes" } else { "" };
        let values = [notice.link.as_str(), notice.matter.as_str(), quiet].map(NSString::from_str);
        let info = NSDictionary::from_slices(
            &keys.each_ref().map(|key| &**key),
            &values.each_ref().map(|value| &**value),
        );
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
        let answer = answered.recv_timeout(PATIENCE);
        self.pictures.forget(&notice.id); // if the system has not taken it along
        match answer {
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

    pub fn take_away(&self) {
        if let Some(center) = center() {
            center.removeAllDeliveredNotifications();
        }
    }

    /// They stay: a click on one starts the app again and leads to its page.
    pub fn end(&self) {}

    /// The name of the category with these buttons, which the system knows once this returns.
    fn category(&self, center: &UNUserNotificationCenter, buttons: &[Button]) -> Retained<NSString> {
        let name = NSString::from_str(&category_name(buttons));
        // One after the other: two at once would each write a set without the other's.
        let mut kept = self.categories.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
        let categories = kept.get_or_insert_with(|| known_categories(center));
        if categories.iter().any(|one| one.identifier().isEqualToString(&name)) {
            return name;
        }
        let actions: Vec<_> = buttons
            .iter()
            .map(|button| {
                UNNotificationAction::actionWithIdentifier_title_options(
                    &NSString::from_str(&button.id),
                    &NSString::from_str(&button.label),
                    // Not `Foreground`: the page says whether its window has to come up.
                    UNNotificationActionOptions::empty(),
                )
            })
            .collect();
        categories.push_back(
            UNNotificationCategory::categoryWithIdentifier_actions_intentIdentifiers_options(
                &name,
                &NSArray::from_retained_slice(&actions),
                &NSArray::new(),
                UNNotificationCategoryOptions::empty(),
            ),
        );
        while categories.len() > CATEGORIES_MOST {
            categories.pop_front();
        }
        let all: Vec<_> = categories.iter().cloned().collect();
        center.setNotificationCategories(&NSSet::from_retained_slice(&all));
        // It is written down behind our back, and a notification that is faster has no buttons. Asking for the
        // set waits for that.
        known_categories(center);
        name
    }
}

/// Those from earlier runs too.
fn known_categories(center: &UNUserNotificationCenter) -> Categories {
    let (answer, answered) = answer_once();
    let block = RcBlock::new(move |found: NonNull<NSSet<UNNotificationCategory>>| {
        // SAFETY: the framework hands over a valid object for the time of the call.
        let found = unsafe { found.as_ref() };
        answer(Handed(found.to_vec()));
    });
    center.getNotificationCategoriesWithCompletionHandler(&block);
    answered
        .recv_timeout(PATIENCE)
        .map(|Handed(found)| found.into())
        .unwrap_or_default()
}

struct Handed(Vec<Retained<UNNotificationCategory>>);
// SAFETY: categories cannot be changed once they are made.
unsafe impl Send for Handed {}

/// The same buttons with the same words are the same category.
fn category_name(buttons: &[Button]) -> String {
    let parts: Vec<String> = buttons.iter().map(|b| format!("{}={}", b.id, b.label)).collect();
    parts.join("\n")
}

fn attachment(id: &str, path: &Path) -> Option<Retained<UNNotificationAttachment>> {
    let url = NSURL::fileURLWithPath(&NSString::from_str(path.to_str()?));
    // SAFETY: no options, whose values could be of the wrong kind.
    unsafe { UNNotificationAttachment::attachmentWithIdentifier_URL_options_error(&NSString::from_str(id), &url, None) }
        .map_err(|error| {
            eprintln!(
                "a notification goes without its picture: {} {}",
                error.domain(),
                error.code()
            )
        })
        .ok()
}

/// A build for development may be told to ask nobody: what it sends goes to the notification center without a
/// banner, where it can be looked at.
fn for_a_trial() -> UNAuthorizationOptions {
    if cfg!(debug_assertions) && std::env::var_os("THINGPRISM_NOTICES_UNASKED").is_some() {
        UNAuthorizationOptions::Provisional
    } else {
        UNAuthorizationOptions::empty()
    }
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
