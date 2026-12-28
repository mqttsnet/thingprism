//! What the shell says by itself, before a page is there to say it. Everything else comes from the page, in
//! the language of the interface.

use tauri::AppHandle;

use crate::settings;

/// The words of the menu at the top of the screen (macOS).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MenuTexts {
    pub about: &'static str,
    pub settings: &'static str,
    pub services: &'static str,
    pub hide: &'static str,
    pub hide_others: &'static str,
    pub show_all: &'static str,
    pub quit: &'static str,
    pub edit: &'static str,
    pub undo: &'static str,
    pub redo: &'static str,
    pub cut: &'static str,
    pub copy: &'static str,
    pub paste: &'static str,
    pub select_all: &'static str,
    pub view: &'static str,
    pub reload: &'static str,
    pub larger: &'static str,
    pub smaller: &'static str,
    pub normal: &'static str,
    pub full_screen: &'static str,
    pub window: &'static str,
    pub minimize: &'static str,
    pub close: &'static str,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Texts {
    pub menu: MenuTexts,
    pub open: &'static str,
    pub quit: &'static str,
    pub still_running: &'static str,
    pub where_it_is: &'static str,
    pub understood: &'static str,
}

const CHINESE: Texts = Texts {
    menu: MenuTexts {
        about: "关于 ThingPrism",
        settings: "设置…",
        services: "服务",
        hide: "隐藏 ThingPrism",
        hide_others: "隐藏其他",
        show_all: "全部显示",
        quit: "退出 ThingPrism",
        edit: "编辑",
        undo: "撤销",
        redo: "重做",
        cut: "剪切",
        copy: "拷贝",
        paste: "粘贴",
        select_all: "全选",
        view: "显示",
        reload: "重新载入",
        larger: "放大",
        smaller: "缩小",
        normal: "实际大小",
        full_screen: "进入或退出全屏",
        window: "窗口",
        minimize: "最小化",
        close: "关闭窗口",
    },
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
    menu: MenuTexts {
        about: "About ThingPrism",
        settings: "Settings…",
        services: "Services",
        hide: "Hide ThingPrism",
        hide_others: "Hide Others",
        show_all: "Show All",
        quit: "Quit ThingPrism",
        edit: "Edit",
        undo: "Undo",
        redo: "Redo",
        cut: "Cut",
        copy: "Copy",
        paste: "Paste",
        select_all: "Select All",
        view: "View",
        reload: "Reload",
        larger: "Zoom In",
        smaller: "Zoom Out",
        normal: "Actual Size",
        full_screen: "Toggle Full Screen",
        window: "Window",
        minimize: "Minimize",
        close: "Close Window",
    },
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

/// The language of [`of`], as the pages name it.
pub fn language(app: &AppHandle) -> &'static str {
    if of(app) == CHINESE {
        "zh-CN"
    } else {
        "en"
    }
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
