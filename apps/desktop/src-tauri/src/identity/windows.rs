//! Windows: Windows Hello, which falls back to the PIN by itself.

use tauri::WebviewWindow;
use windows::core::{factory, HSTRING};
use windows::Security::Credentials::UI::{
    UserConsentVerificationResult, UserConsentVerifier, UserConsentVerifierAvailability,
};
use windows::Win32::System::WinRT::IUserConsentVerifierInterop;
use windows_future::IAsyncOperation;

use super::Check;

pub fn available() -> Check {
    let ready = UserConsentVerifier::CheckAvailabilityAsync()
        .and_then(|asked| asked.join())
        .is_ok_and(|answer| answer == UserConsentVerifierAvailability::Available);
    Check {
        available: ready,
        name: ready.then_some("Windows Hello"),
    }
}

/// The dialog belongs to the main window, or it would open behind it.
pub fn confirm(window: &WebviewWindow, reason: &str) -> Result<bool, String> {
    let owner = window.hwnd().map_err(|error| error.to_string())?;
    let ask = || -> windows::core::Result<bool> {
        let verifier = factory::<UserConsentVerifier, IUserConsentVerifierInterop>()?;
        // SAFETY: the window is alive as long as `window` is.
        let asked: IAsyncOperation<UserConsentVerificationResult> =
            unsafe { verifier.RequestVerificationForWindowAsync(owner, &HSTRING::from(reason))? };
        Ok(asked.join()? == UserConsentVerificationResult::Verified)
    };
    ask().map_err(|error| error.to_string())
}
