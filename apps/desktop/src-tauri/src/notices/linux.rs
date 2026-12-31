//! Linux: the desktop's notification service on the session bus (`org.freedesktop.Notifications`).
//!
//! There is no permission to ask for; whether something is shown is a setting of the desktop. A click is
//! reported by a signal to whoever is connected, so the connection stays open.

use std::collections::HashMap;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use zbus::blocking::{Connection, MessageIterator, Proxy};
use zbus::zvariant::Value;
use zbus::MatchRule;

use super::super::pictures::Pictures;
use super::{Notice, OnClick, Permission};

const SERVICE: &str = "org.freedesktop.Notifications";
const PATH: &str = "/org/freedesktop/Notifications";
/// The name a click on the notification itself has in the specification.
const CLICKED: &str = "default";
const PATIENCE: Duration = Duration::from_secs(5);

/// What the desktop shows now: its number, and what we know it by.
type Shown = Arc<Mutex<HashMap<u32, Notice>>>;

pub struct System {
    name: String,
    icon: String,
    on_click: OnClick,
    pictures: Pictures,
    bus: OnceLock<Option<Connection>>,
    shown: Shown,
}

impl System {
    pub fn new(app_id: &str, name: &str, pictures: Pictures, on_click: OnClick) -> Self {
        Self {
            name: name.into(),
            icon: icon_name(app_id),
            on_click,
            pictures,
            bus: OnceLock::new(),
            shown: Shown::default(),
        }
    }

    /// Opened with the first notification: a computer without a desktop has none to connect to.
    fn bus(&self) -> Option<&Connection> {
        self.bus
            .get_or_init(|| {
                let bus = zbus::blocking::connection::Builder::session()
                    .and_then(|builder| builder.method_timeout(PATIENCE).build())
                    .ok()?;
                listen(&bus, self.shown.clone(), self.on_click.clone()).ok()?;
                Some(bus)
            })
            .as_ref()
    }

    pub fn permission(&self) -> Permission {
        let there = self.bus().is_some_and(|bus| {
            Proxy::new(bus, SERVICE, PATH, SERVICE)
                .and_then(|service| service.call::<_, _, (String, String, String, String)>("GetServerInformation", &()))
                .is_ok()
        });
        if there {
            Permission::Granted
        } else {
            Permission::Refused
        }
    }

    pub fn request(&self) -> Permission {
        self.permission()
    }

    pub fn show(&self, notice: &Notice) -> Result<(), String> {
        let bus = self.bus().ok_or("no session bus")?;
        if notice.quiet {
            // A desktop shows whatever replaces another one anew: here the first one only goes.
            self.close(std::slice::from_ref(&notice.id));
            return Ok(());
        }
        let service = Proxy::new(bus, SERVICE, PATH, SERVICE).map_err(|e| e.to_string())?;
        let replaces = self.number_of(&notice.id).unwrap_or(0);
        let mut hints: HashMap<&str, Value<'_>> = HashMap::from([("desktop-entry", Value::from(self.icon.as_str()))]);
        if notice.sound {
            hints.insert("sound-name", Value::from("message-new-instant"));
        } else {
            hints.insert("suppress-sound", Value::from(true));
        }
        // Beside the words, where the desktop shows pictures; the icon of the app stays.
        let picture = self.pictures.keep(&notice.id, &notice.picture);
        if let Some(path) = picture.as_deref().and_then(|path| path.to_str()) {
            hints.insert("image-path", Value::from(path));
        }
        // The body may hold simple markup: what users have typed must not become any.
        let body = escaped(&notice.body);
        // Name and words in turn. A desktop that has no buttons leaves them out.
        let mut actions = vec![CLICKED, ""];
        for button in &notice.buttons {
            actions.extend([button.id.as_str(), button.label.as_str()]);
        }
        let number: u32 = service
            .call(
                "Notify",
                &(
                    &self.name,
                    replaces,
                    &self.icon,
                    notice.heading(),
                    body,
                    &actions[..],
                    hints,
                    -1_i32,
                ),
            )
            .map_err(|error| error.to_string())?;
        let mut shown = lock(&self.shown);
        shown.retain(|_, one| one.id != notice.id);
        let kept = Notice {
            picture: Vec::new(),
            ..notice.clone()
        };
        shown.insert(number, kept);
        Ok(())
    }

    pub fn close(&self, ids: &[String]) {
        for id in ids {
            let (Some(number), Some(bus)) = (self.number_of(id), self.bus()) else {
                continue;
            };
            lock(&self.shown).remove(&number);
            self.pictures.forget(id);
            if let Ok(service) = Proxy::new(bus, SERVICE, PATH, SERVICE) {
                let _ = service.call::<_, _, ()>("CloseNotification", &(number,));
            }
        }
    }

    /// The desktop would take them away itself, or leave them without a use.
    pub fn end(&self) {
        self.take_away();
    }

    pub fn take_away(&self) {
        let ids: Vec<String> = lock(&self.shown).values().map(|notice| notice.id.clone()).collect();
        self.close(&ids);
        self.pictures.forget_all();
    }

    fn number_of(&self, id: &str) -> Option<u32> {
        lock(&self.shown)
            .iter()
            .find_map(|(number, notice)| (notice.id == id).then_some(*number))
    }
}

fn lock(shown: &Shown) -> std::sync::MutexGuard<'_, HashMap<u32, Notice>> {
    shown.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Hears of clicks for as long as the program runs.
fn listen(bus: &Connection, shown: Shown, on_click: OnClick) -> zbus::Result<()> {
    let rule = MatchRule::builder()
        .msg_type(zbus::message::Type::Signal)
        .interface(SERVICE)?
        .path(PATH)?
        .build();
    let signals = MessageIterator::for_match_rule(rule, bus, None)?;
    std::thread::Builder::new()
        .name("notices".into())
        .spawn(move || {
            for message in signals.flatten() {
                match message.header().member().map(|name| name.as_str()) {
                    Some("ActionInvoked") => {
                        let Ok((number, action)) = message.body().deserialize::<(u32, String)>() else {
                            continue;
                        };
                        // Every program hears of every notification: only ours are in the list.
                        let Some(notice) = lock(&shown).get(&number).cloned() else {
                            continue;
                        };
                        if action == CLICKED {
                            on_click(notice.click(None));
                        } else if notice.buttons.iter().any(|button| button.id == action) {
                            on_click(notice.click(Some(action)));
                        }
                    }
                    // It goes from the list of the desktop as well, so it cannot be clicked any more.
                    Some("NotificationClosed") => {
                        if let Ok((number, _why)) = message.body().deserialize::<(u32, u32)>() {
                            lock(&shown).remove(&number);
                        }
                    }
                    _ => {}
                }
            }
        })
        .map_err(|error| zbus::Error::Failure(error.to_string()))?;
    Ok(())
}

/// The packages install icon and desktop entry under the name of the program.
fn icon_name(_app_id: &str) -> String {
    std::env::current_exe()
        .ok()
        .and_then(|path| Some(path.file_name()?.to_string_lossy().into_owned()))
        .unwrap_or_else(|| "thingprism-desktop".into())
}

fn escaped(text: &str) -> String {
    text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
}

/// Every desktop has its own settings program; the first that starts is the right one.
pub fn open_settings(_app_id: &str) -> Result<(), String> {
    const PROGRAMS: [(&str, &[&str]); 4] = [
        ("gnome-control-center", &["notifications"]),
        ("systemsettings", &["kcm_notifications"]),
        ("cinnamon-settings", &["notifications"]),
        ("xfce4-notifyd-config", &[]),
    ];
    PROGRAMS
        .iter()
        .any(|(program, arguments)| std::process::Command::new(program).args(*arguments).spawn().is_ok())
        .then_some(())
        .ok_or_else(|| "no settings program found".into())
}

/// GNOME says it on the session bus. Elsewhere there is no answer everybody agrees on (KDE's is in
/// seconds or milliseconds, depending on whom one asks), so the page's own clock has to do.
pub fn idle_seconds() -> Option<f64> {
    static BUS: OnceLock<Option<Connection>> = OnceLock::new();
    const MONITOR: &str = "org.gnome.Mutter.IdleMonitor";
    let bus = BUS
        .get_or_init(|| {
            zbus::blocking::connection::Builder::session()
                .and_then(|builder| builder.method_timeout(Duration::from_secs(1)).build())
                .ok()
        })
        .as_ref()?;
    let monitor = Proxy::new(bus, MONITOR, "/org/gnome/Mutter/IdleMonitor/Core", MONITOR).ok()?;
    let milliseconds: u64 = monitor.call("GetIdletime", &()).ok()?;
    Some(milliseconds as f64 / 1000.0)
}
