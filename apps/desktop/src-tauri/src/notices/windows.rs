//! Windows: toast notifications (`Windows.UI.Notifications`).
//!
//! They belong to the app's identifier, which the installers put on the shortcut in the start menu;
//! started from anywhere else, Windows shows none. A click is reported to the running program, also from
//! the notification center, as long as the toast object lives, so it is kept. When the program ends, the
//! toasts are taken away: a click on one would do nothing.

use std::collections::HashMap;
use std::sync::{Mutex, MutexGuard};

use windows::core::{IInspectable, HSTRING};
use windows::Data::Xml::Dom::XmlDocument;
use windows::Foundation::TypedEventHandler;
use windows::Win32::System::SystemInformation::GetTickCount;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
use windows::UI::Notifications::{NotificationSetting, ToastNotification, ToastNotificationManager, ToastNotifier};

use super::{Click, Notice, OnClick, Permission};

const GROUP: &str = "notices";

pub struct System {
    app_id: HSTRING,
    on_click: OnClick,
    shown: Mutex<HashMap<String, ToastNotification>>,
}

impl System {
    pub fn new(app_id: &str, _name: &str, on_click: OnClick) -> Self {
        Self {
            app_id: app_id.into(),
            on_click,
            shown: Mutex::default(),
        }
    }

    fn notifier(&self) -> windows::core::Result<ToastNotifier> {
        ToastNotificationManager::CreateToastNotifierWithId(&self.app_id)
    }

    /// Windows asks nobody; it only knows whether they were switched off.
    pub fn permission(&self) -> Permission {
        match self.notifier().and_then(|notifier| notifier.Setting()) {
            Ok(NotificationSetting::Enabled) => Permission::Granted,
            Ok(_) => Permission::Denied,
            // An app that has sent nothing yet is not in the list of Windows, and has no setting there.
            Err(_) => Permission::Granted,
        }
    }

    pub fn request(&self) -> Permission {
        self.permission()
    }

    pub fn show(&self, notice: &Notice) -> Result<(), String> {
        self.send(notice)
            .map_err(|error| format!("{:#010x} {}", error.code().0, error.message()))
    }

    fn send(&self, notice: &Notice) -> windows::core::Result<()> {
        let xml = XmlDocument::new()?;
        xml.LoadXml(&HSTRING::from(toast_xml(notice)))?;
        let toast = ToastNotification::CreateToastNotification(&xml)?;
        toast.SetTag(&tag_of(&notice.id))?;
        toast.SetGroup(&GROUP.into())?;
        let click = Click {
            id: notice.id.clone(),
            link: notice.link.clone(),
        };
        let on_click = self.on_click.clone();
        toast.Activated(&TypedEventHandler::<ToastNotification, IInspectable>::new(
            move |_, _| {
                on_click(click.clone());
                Ok(())
            },
        ))?;
        self.notifier()?.Show(&toast)?;
        self.shown().insert(notice.id.clone(), toast);
        Ok(())
    }

    pub fn close(&self, ids: &[String]) {
        let history = ToastNotificationManager::History();
        for id in ids {
            self.shown().remove(id);
            if let Ok(history) = &history {
                let _ = history.RemoveGroupedTagWithId(&tag_of(id), &GROUP.into(), &self.app_id);
            }
        }
    }

    /// The program ends, and with it whoever hears of a click.
    pub fn end(&self) {
        if let Ok(history) = ToastNotificationManager::History() {
            let _ = history.ClearWithId(&self.app_id);
        }
    }

    fn shown(&self) -> MutexGuard<'_, HashMap<String, ToastNotification>> {
        self.shown.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }
}

/// A tag has at most 64 characters; the ids of notifications have 36.
fn tag_of(id: &str) -> HSTRING {
    id.chars().take(64).collect::<String>().into()
}

fn toast_xml(notice: &Notice) -> String {
    let sound = if notice.sound {
        r#"<audio src="ms-winsoundevent:Notification.Default"/>"#
    } else {
        r#"<audio silent="true"/>"#
    };
    format!(
        r#"<toast><visual><binding template="ToastGeneric"><text>{}</text><text>{}</text></binding></visual>{sound}</toast>"#,
        escaped(&notice.title),
        escaped(&notice.body),
    )
}

/// What users have typed must not become XML, and characters XML does not know would end the toast.
fn escaped(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control() || matches!(c, '\n' | '\t'))
        .map(|c| match c {
            '&' => "&amp;".into(),
            '<' => "&lt;".into(),
            '>' => "&gt;".into(),
            '"' => "&quot;".into(),
            '\'' => "&apos;".into(),
            _ => c.to_string(),
        })
        .collect()
}

pub fn open_settings(_app_id: &str) -> Result<(), String> {
    open::that_detached("ms-settings:notifications").map_err(|error| error.to_string())
}

/// How long nobody has touched this computer.
pub fn idle_seconds() -> Option<f64> {
    let mut last = LASTINPUTINFO {
        cbSize: size_of::<LASTINPUTINFO>() as u32,
        dwTime: 0,
    };
    // SAFETY: the structure is ours and says its own size.
    let known = unsafe { GetLastInputInfo(&mut last) }.as_bool();
    // Both count milliseconds since the start and begin again after 49 days.
    known.then(|| f64::from(unsafe { GetTickCount() }.wrapping_sub(last.dwTime)) / 1000.0)
}
