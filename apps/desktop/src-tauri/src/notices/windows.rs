//! Windows: toast notifications (`Windows.UI.Notifications`).
//!
//! They belong to the app's identifier, which the installers put on the shortcut in the start menu;
//! started from anywhere else, Windows shows none. A click is reported to the running program, also from
//! the notification center, as long as the toast object lives, so it is kept. When the program ends, the
//! toasts are taken away: a click on one would do nothing.

use std::collections::HashMap;
use std::path::Path;
use std::sync::{Mutex, MutexGuard};

use windows::core::{IInspectable, Interface, HSTRING};
use windows::Data::Xml::Dom::XmlDocument;
use windows::Foundation::TypedEventHandler;
use windows::Win32::System::SystemInformation::GetTickCount;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
use windows::UI::Notifications::{
    NotificationSetting, ToastActivatedEventArgs, ToastNotification, ToastNotificationManager, ToastNotifier,
};

use super::super::pictures::Pictures;
use super::{Notice, OnClick, Permission};

const GROUP: &str = "notices";

pub struct System {
    app_id: HSTRING,
    on_click: OnClick,
    /// Windows reads the file whenever it draws the toast, so it stays as long as that does.
    pictures: Pictures,
    shown: Mutex<HashMap<String, ToastNotification>>,
}

impl System {
    pub fn new(app_id: &str, _name: &str, pictures: Pictures, on_click: OnClick) -> Self {
        Self {
            app_id: app_id.into(),
            on_click,
            pictures,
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
        let picture = self.pictures.keep(&notice.id, &notice.picture);
        xml.LoadXml(&HSTRING::from(toast_xml(notice, picture.as_deref())))?;
        let toast = ToastNotification::CreateToastNotification(&xml)?;
        toast.SetTag(&tag_of(&notice.id))?;
        toast.SetGroup(&GROUP.into())?;
        toast.SetSuppressPopup(notice.quiet)?;
        let (about, on_click) = (notice.clone(), self.on_click.clone());
        toast.Activated(&TypedEventHandler::<ToastNotification, IInspectable>::new(
            move |_, pressed| {
                // A press on the toast itself has no arguments; one on a button has what the button is called.
                let button = pressed
                    .as_ref()
                    .and_then(|args| args.cast::<ToastActivatedEventArgs>().ok())
                    .and_then(|args| args.Arguments().ok())
                    .map(|text| text.to_string())
                    .filter(|text| about.buttons.iter().any(|button| button.id == *text));
                on_click(about.click(button));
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
            self.pictures.forget(id);
            if let Ok(history) = &history {
                let _ = history.RemoveGroupedTagWithId(&tag_of(id), &GROUP.into(), &self.app_id);
            }
        }
    }

    pub fn take_away(&self) {
        if let Ok(history) = ToastNotificationManager::History() {
            let _ = history.ClearWithId(&self.app_id);
        }
        self.shown().clear();
        self.pictures.forget_all();
    }

    /// The program ends, and with it whoever hears of a click.
    pub fn end(&self) {
        self.take_away();
    }

    fn shown(&self) -> MutexGuard<'_, HashMap<String, ToastNotification>> {
        self.shown.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }
}

/// A tag has at most 64 characters; the ids of notifications have 36.
fn tag_of(id: &str) -> HSTRING {
    id.chars().take(64).collect::<String>().into()
}

/// Two lines, and below them, smaller, whose it is.
fn toast_xml(notice: &Notice, picture: Option<&Path>) -> String {
    let sound = if notice.sound && !notice.quiet {
        r#"<audio src="ms-winsoundevent:Notification.Default"/>"#
    } else {
        r#"<audio silent="true"/>"#
    };
    let whose = match notice.subtitle.as_str() {
        "" => String::new(),
        text => format!(r#"<text placement="attribution">{}</text>"#, escaped(text)),
    };
    let picture = picture.and_then(Path::to_str).map_or(String::new(), |path| {
        format!(r#"<image placement="appLogoOverride" src="{}"/>"#, escaped(path))
    });
    let buttons: String = notice
        .buttons
        .iter()
        .map(|button| {
            format!(
                r#"<action content="{}" arguments="{}"/>"#,
                escaped(&button.label),
                escaped(&button.id)
            )
        })
        .collect();
    let actions = if buttons.is_empty() {
        buttons
    } else {
        format!("<actions>{buttons}</actions>")
    };
    format!(
        r#"<toast><visual><binding template="ToastGeneric"><text>{}</text><text>{}</text>{whose}{picture}</binding></visual>{actions}{sound}</toast>"#,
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

#[cfg(test)]
mod tests {
    use super::super::Button;
    use super::*;

    #[test]
    fn a_toast_has_what_the_notice_has_and_nothing_that_was_typed_becomes_xml() {
        let plain = Notice {
            title: "a <b> & \"c\"".into(),
            body: "x\u{1}y".into(),
            ..Notice::default()
        };
        let xml = toast_xml(&plain, None);
        assert!(xml.contains("<text>a &lt;b&gt; &amp; &quot;c&quot;</text><text>xy</text></binding>"));
        assert!(!xml.contains("<actions>") && !xml.contains("<image"));
        let full = Notice {
            subtitle: "OpenAI".into(),
            buttons: vec![Button {
                id: "accept_switch".into(),
                label: "换成「<个人>」".into(),
            }],
            ..plain
        };
        let xml = toast_xml(&full, Some(Path::new(r"C:\Users\A & B\n.png")));
        assert!(xml.contains(r#"<text placement="attribution">OpenAI</text>"#));
        assert!(xml.contains(r#"src="C:\Users\A &amp; B\n.png""#));
        assert!(
            xml.contains(r#"<actions><action content="换成「&lt;个人&gt;」" arguments="accept_switch"/></actions>"#)
        );
        for one in [toast_xml(&full, None), xml] {
            XmlDocument::new().unwrap().LoadXml(&HSTRING::from(one)).unwrap();
        }
    }
}
