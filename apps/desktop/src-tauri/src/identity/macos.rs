//! macOS: Touch ID, or the password of the account where there is no sensor or the finger is not known.

use std::cell::Cell;
use std::sync::mpsc;

use block2::RcBlock;
use objc2::runtime::Bool;
use objc2_foundation::{NSError, NSString};
use objc2_local_authentication::{LABiometryType, LAContext, LAPolicy};
use tauri::WebviewWindow;

use super::Check;

pub fn available() -> Check {
    // SAFETY: plain calls on an object that is made here and stays in this thread.
    unsafe {
        let context = LAContext::new();
        let finger = context
            .canEvaluatePolicy_error(LAPolicy::DeviceOwnerAuthenticationWithBiometrics)
            .is_ok()
            && context.biometryType() == LABiometryType::TouchID;
        Check {
            available: context
                .canEvaluatePolicy_error(LAPolicy::DeviceOwnerAuthentication)
                .is_ok(),
            name: finger.then_some("Touch ID"),
        }
    }
}

pub fn confirm(_window: &WebviewWindow, reason: &str) -> Result<bool, String> {
    let (said, answer) = mpsc::channel();
    let said = Cell::new(Some(said));
    let reply = RcBlock::new(move |confirmed: Bool, _error: *mut NSError| {
        if let Some(said) = said.take() {
            let _ = said.send(confirmed.as_bool());
        }
    });
    // A new context each time: a used one would remember the last answer.
    // SAFETY: the context lives until the answer has come, which ends this function.
    let context = unsafe { LAContext::new() };
    unsafe {
        context.evaluatePolicy_localizedReason_reply(
            LAPolicy::DeviceOwnerAuthentication,
            &NSString::from_str(reason),
            &reply,
        );
    }
    answer.recv().map_err(|error| error.to_string())
}
