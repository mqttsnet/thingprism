//! Linux: polkit asks for the user's own password in the desktop's dialog.
//!
//! polkit asks only about actions it knows from a file in the system
//! (`linux/com.mqttsnet.thingprism.policy`), which the .deb and .rpm packages install. An AppImage installs
//! nothing, so there it is not available.

use std::collections::HashMap;

use tauri::WebviewWindow;
use zbus::blocking::{Connection, Proxy};
use zbus::zvariant::Value;

use super::Check;

const ACTION: &str = "com.mqttsnet.thingprism.confirm";
/// polkit may open a dialog and wait for the answer.
const ASK: u32 = 1;

/// Name, description, message, vendor, vendor's address, icon, the three defaults, annotations.
type Action = (
    String,
    String,
    String,
    String,
    String,
    String,
    u32,
    u32,
    u32,
    HashMap<String, String>,
);

pub fn available() -> Check {
    Check {
        available: known().unwrap_or(false),
        name: None,
    }
}

fn known() -> zbus::Result<bool> {
    let bus = Connection::system()?;
    let actions: Vec<Action> = authority(&bus)?.call("EnumerateActions", &("",))?;
    Ok(actions.iter().any(|action| action.0 == ACTION))
}

/// The dialog's text comes from the policy file, in the language of the desktop.
pub fn confirm(_window: &WebviewWindow, _reason: &str) -> Result<bool, String> {
    ask().map_err(|error| error.to_string())
}

fn ask() -> zbus::Result<bool> {
    let bus = Connection::system()?;
    let name = bus
        .unique_name()
        .map(ToString::to_string)
        .ok_or_else(|| zbus::Error::Failure("no name on the system bus".to_owned()))?;
    let who = ("system-bus-name", HashMap::from([("name", Value::from(name))]));
    let details: HashMap<&str, &str> = HashMap::new();
    let answer: (bool, bool, HashMap<String, String>) =
        authority(&bus)?.call("CheckAuthorization", &(who, ACTION, details, ASK, ""))?;
    Ok(answer.0)
}

fn authority(bus: &Connection) -> zbus::Result<Proxy<'_>> {
    Proxy::new(
        bus,
        "org.freedesktop.PolicyKit1",
        "/org/freedesktop/PolicyKit1/Authority",
        "org.freedesktop.PolicyKit1.Authority",
    )
}
