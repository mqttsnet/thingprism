//! What the shell says by itself, before a page is there to say it. Everything else comes from the page, in
//! the language of the interface.

use tauri::AppHandle;

use crate::settings;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Texts {
    pub open: &'static str,
    pub quit: &'static str,
    pub still_running: &'static str,
    pub where_it_is: &'static str,
    pub understood: &'static str,
}

const CHINESE: Texts = Texts {
    open: "打开 ThingPrism",
    quit: "退出",
    still_running: "ThingPrism 还在运行",
    where_it_is: if cfg!(target_os = "macos") {
        "它在屏幕上方的菜单栏里，退出也在那里。不想留着，在 设置 → 通用 里改。"
    } else {
        "它在任务栏的托盘里，退出也在那里。不想留着，在 设置 → 通用 里改。"
    },
    understood: "知道了",
};

const ENGLISH: Texts = Texts {
    open: "Open ThingPrism",
    quit: "Quit",
    still_running: "ThingPrism is still running",
    where_it_is: if cfg!(target_os = "macos") {
        "It is in the menu bar at the top of the screen, and so is Quit. To change this, go to Settings → General."
    } else {
        "It is in the system tray, and so is Quit. To change this, go to Settings → General."
    },
    understood: "OK",
};

pub fn of(app: &AppHandle) -> Texts {
    in_language(settings::get(app).language.as_deref().unwrap_or(&system()))
}

/// Chinese for every kind of Chinese, English for everybody else: the languages the interface has.
fn in_language(language: &str) -> Texts {
    if language.to_ascii_lowercase().starts_with("zh") {
        CHINESE
    } else {
        ENGLISH
    }
}

/// What the computer calls the person who uses it; empty when it does not say.
pub fn name_of_the_user() -> String {
    #[cfg(target_os = "macos")]
    let full = objc2_foundation::NSFullUserName().to_string();
    #[cfg(not(target_os = "macos"))]
    let full = String::new();
    let short = || ["USERNAME", "USER"].iter().find_map(|name| std::env::var(name).ok());
    if full.trim().is_empty() {
        short().unwrap_or_default()
    } else {
        full
    }
}

/// The language of the system, until the page has said which one the interface has.
#[cfg(target_os = "macos")]
fn system() -> String {
    objc2_foundation::NSLocale::preferredLanguages()
        .firstObject()
        .map(|language| language.to_string())
        .unwrap_or_default()
}

#[cfg(windows)]
fn system() -> String {
    let mut name = [0u16; 85];
    // SAFETY: the buffer is as long as the system says a name can be, and the call is told that length.
    let length = unsafe { windows::Win32::Globalization::GetUserDefaultLocaleName(&mut name) };
    String::from_utf16_lossy(&name[..usize::try_from(length - 1).unwrap_or_default()])
}

#[cfg(target_os = "linux")]
fn system() -> String {
    ["LC_ALL", "LC_MESSAGES", "LANG"]
        .iter()
        .find_map(|name| std::env::var(name).ok().filter(|value| !value.is_empty()))
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_of_two_languages() {
        for chinese in ["zh-CN", "zh_CN.UTF-8", "zh-Hant-TW"] {
            assert_eq!(in_language(chinese), CHINESE, "{chinese}");
        }
        for other in ["en", "en_US.UTF-8", "C", "ja-JP", ""] {
            assert_eq!(in_language(other), ENGLISH, "{other}");
        }
    }
}
