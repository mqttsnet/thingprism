//! What stands by the icon in the menu bar: what is left, as a number or as a ring, and what the system says when
//! the pointer rests on it. Only macOS has room for the first two.

use std::cell::RefCell;

use tauri::image::Image;
use tauri::AppHandle;

use super::told::{Beside, Glance};
use crate::tray;

/// What the icon looks like now, so that only what changed is set.
#[derive(Clone, Debug, Default, PartialEq)]
struct Shown {
    text: Option<String>,
    low: bool,
    ring: Option<u8>,
    tooltip: Option<String>,
    /// A click on it shows the glance and not the menu.
    glance: bool,
}

thread_local! {
    /// At first as `tray` makes it.
    static SHOWN: RefCell<Shown> = RefCell::new(Shown::new(None, false));
}

impl Shown {
    fn new(told: Option<&Glance>, glance: bool) -> Self {
        let Some(told) = told else {
            return Self {
                tooltip: Some("ThingPrism".to_owned()),
                ..Self::default()
            };
        };
        let percent = told.percent.map(whole);
        Self {
            text: percent
                .filter(|_| told.beside == Beside::Percent)
                .map(|percent| format!("{percent}%")),
            low: told.low,
            ring: percent.filter(|_| told.beside == Beside::Ring),
            tooltip: if told.tooltip.is_empty() {
                Some("ThingPrism".to_owned())
            } else {
                Some(told.tooltip.clone())
            }
            // Two things that say the same would lie on each other.
            .filter(|_| !(glance && told.hover)),
            glance,
        }
    }
}

/// Nothing is left only when nothing is left, and all of it only when nothing was used.
fn whole(percent: f64) -> u8 {
    let near = percent.clamp(0.0, 100.0).round();
    #[expect(
        clippy::cast_possible_truncation,
        clippy::cast_sign_loss,
        reason = "it is between 1 and 100"
    )]
    match near as u8 {
        0 if percent > 0.0 => 1,
        100 if percent < 100.0 => 99,
        near => near,
    }
}

/// `told`: none while nothing is to be seen. `glance`: a click shows the glance.
pub fn show(app: &AppHandle, told: Option<&Glance>, glance: bool) {
    let next = Shown::new(told, glance);
    let before = SHOWN.replace(next.clone());
    let Some(icon) = tray::icon(app) else { return };
    if next == before {
        return;
    }
    let result = (|| {
        if next.tooltip != before.tooltip {
            icon.set_tooltip(next.tooltip.as_deref())?;
        }
        if next.glance != before.glance {
            tray::menu_on_click(&icon, !next.glance)?;
        }
        #[cfg(target_os = "macos")]
        {
            if next.ring != before.ring {
                let plain = tray::template();
                icon.set_icon_templated(Some(match next.ring {
                    Some(percent) => with_ring(&plain, percent),
                    None => plain,
                }))?;
            }
            if (&next.text, next.low) != (&before.text, before.low) {
                icon.set_title(next.text.as_deref())?;
                if next.low {
                    let text = next.text.clone().unwrap_or_default();
                    icon.with_inner_tray_icon(move |icon| {
                        if let Some(item) = icon.ns_status_item() {
                            macos::warn(&item, &text);
                        }
                    })?;
                }
            }
        }
        Ok::<_, tauri::Error>(())
    })();
    if let Err(error) = result {
        eprintln!("the icon could not be changed: {error}");
    }
}

/// The icon looks pressed while its glance is there, as with a menu.
pub fn mark(app: &AppHandle, pressed: bool) {
    #[cfg(target_os = "macos")]
    if let Some(icon) = tray::icon(app) {
        let _ = icon.with_inner_tray_icon(move |icon| {
            if let Some(item) = icon.ns_status_item() {
                macos::press(&item, pressed);
            }
        });
    }
    #[cfg(not(target_os = "macos"))]
    let _ = (app, pressed);
}

/// The icon with a ring to its right that is as full as there is left. One colour with different strength: macOS
/// gives it the colour the menu bar needs.
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
fn with_ring(icon: &Image<'_>, percent: u8) -> Image<'static> {
    const OUTER: f64 = 14.0;
    const INNER: f64 = 9.0;
    const SPACE: u32 = 6;
    /// Each pixel is looked at in this many places each way, or the edges would have steps.
    const FINE: u32 = 4;
    let (width, height) = (icon.width(), icon.height());
    let all = width + SPACE + 28 + 2;
    let mut pixels = vec![0; (all * height * 4) as usize];
    for (from, to) in icon
        .rgba()
        .chunks_exact((width * 4) as usize)
        .zip(pixels.chunks_exact_mut((all * 4) as usize))
    {
        to[..from.len()].copy_from_slice(from);
    }
    let (middle_x, middle_y) = (f64::from(width + SPACE) + OUTER, f64::from(height) / 2.0);
    let left = f64::from(percent) / 100.0;
    for y in 0..height {
        for x in width..all {
            let mut strength = 0.0;
            for n in 0..FINE * FINE {
                let part = |n: u32| (f64::from(n) + 0.5) / f64::from(FINE);
                let (dx, dy) = (
                    f64::from(x) + part(n % FINE) - middle_x,
                    f64::from(y) + part(n / FINE) - middle_y,
                );
                if (INNER..OUTER).contains(&dx.hypot(dy)) {
                    // From the top, with the clock.
                    let turn = (dx.atan2(-dy) / std::f64::consts::TAU).rem_euclid(1.0);
                    strength += if turn < left { 1.0 } else { 0.28 };
                }
            }
            #[expect(clippy::cast_possible_truncation, clippy::cast_sign_loss, reason = "a part of 255")]
            let alpha = (strength / f64::from(FINE * FINE) * 255.0).round() as u8;
            pixels[((y * all + x) * 4 + 3) as usize] = alpha;
        }
    }
    Image::new_owned(pixels, all, height)
}

#[cfg(target_os = "macos")]
mod macos {
    use objc2::{AnyThread, MainThreadMarker};
    use objc2_app_kit::{NSColor, NSFont, NSFontAttributeName, NSForegroundColorAttributeName, NSStatusItem};
    use objc2_foundation::{NSAttributedString, NSDictionary, NSString};

    /// Little is left: the number gets the colour the system warns with.
    pub fn warn(item: &NSStatusItem, text: &str) {
        let Some(button) = MainThreadMarker::new().and_then(|mtm| item.button(mtm)) else {
            return;
        };
        let (font, colour) = (NSFont::menuBarFontOfSize(0.0), NSColor::systemOrangeColor());
        // SAFETY: two names AppKit has, each with a value of its kind.
        let text = unsafe {
            NSAttributedString::initWithString_attributes(
                NSAttributedString::alloc(),
                &NSString::from_str(text),
                Some(&NSDictionary::from_slices(
                    &[NSFontAttributeName, NSForegroundColorAttributeName],
                    &[font.as_ref(), colour.as_ref()],
                )),
            )
        };
        button.setAttributedTitle(&text);
    }

    pub fn press(item: &NSStatusItem, pressed: bool) {
        if let Some(button) = MainThreadMarker::new().and_then(|mtm| item.button(mtm)) {
            button.highlight(pressed);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn told(beside: Beside, percent: f64) -> Glance {
        Glance {
            hover: true,
            beside,
            percent: Some(percent),
            low: false,
            tooltip: "公司 81%".to_owned(),
        }
    }

    #[test]
    fn while_locked_the_icon_says_nothing() {
        let shown = Shown::new(None, false);
        assert_eq!((shown.text, shown.ring), (None, None));
        assert_eq!(shown.tooltip.as_deref(), Some("ThingPrism"));
    }

    #[test]
    fn a_number_or_a_ring_and_not_both() {
        let shown = Shown::new(Some(&told(Beside::Percent, 80.6)), true);
        assert_eq!((shown.text.as_deref(), shown.ring), (Some("81%"), None));
        let shown = Shown::new(Some(&told(Beside::Ring, 80.6)), true);
        assert_eq!((shown.text, shown.ring), (None, Some(81)));
        let shown = Shown::new(Some(&told(Beside::None, 80.6)), true);
        assert_eq!((shown.text, shown.ring), (None, None));
    }

    #[test]
    fn the_system_says_what_the_glance_does_not() {
        let mut told = told(Beside::None, 5.0);
        assert_eq!(Shown::new(Some(&told), true).tooltip, None);
        assert_eq!(Shown::new(Some(&told), false).tooltip.as_deref(), Some("公司 81%"));
        told.hover = false;
        assert_eq!(Shown::new(Some(&told), true).tooltip.as_deref(), Some("公司 81%"));
    }

    #[test]
    fn a_little_is_not_nothing_and_nearly_all_is_not_all() {
        for (percent, whole_) in [(0.0, 0), (0.2, 1), (49.5, 50), (99.7, 99), (100.0, 100)] {
            assert_eq!(whole(percent), whole_, "{percent}");
        }
    }

    #[test]
    fn the_ring_is_as_full_as_there_is_left() {
        let icon = Image::new_owned(vec![0; 44 * 44 * 4], 44, 44);
        let strength = |percent: u8| {
            let ring = with_ring(&icon, percent);
            assert_eq!((ring.width(), ring.height()), (80, 44));
            // Black everywhere: only how strong it is counts for the menu bar.
            assert!(ring.rgba().chunks_exact(4).all(|pixel| pixel[..3] == [0, 0, 0]));
            let all: f64 = ring.rgba().chunks_exact(4).map(|pixel| f64::from(pixel[3])).sum();
            all
        };
        let (none, half, full) = (strength(0), strength(50), strength(100));
        assert!(none > 0.0 && (none / full - 0.28).abs() < 0.01);
        assert!((half / full - 0.64).abs() < 0.01);

        // A quarter: the right upper part is strong, the left lower one is not.
        let ring = with_ring(&icon, 25);
        let at = |x: u32, y: u32| ring.rgba()[((y * 80 + x) * 4 + 3) as usize];
        assert!(at(64 + 8, 22 - 8) > 200);
        assert!((1..100).contains(&at(64 - 8, 22 + 8)));
        assert_eq!(at(64, 22), 0);
    }
}
