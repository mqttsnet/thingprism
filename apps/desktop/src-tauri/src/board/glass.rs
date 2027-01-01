//! The glass under the cards on macOS: the system's own, one view per card below the see-through page.
//! `NSGlassEffectView` from macOS 26 on, `NSVisualEffectView` before.
//!
//! It moves as the page moves the card that lies on it, comes and goes with it, and all of it on the main thread.

use std::cell::Cell;
use std::collections::HashMap;

use block2::RcBlock;
use objc2::rc::Retained;
use objc2::runtime::Bool;
use objc2::MainThreadMarker;
use objc2_app_kit::{
    NSAutoresizingMaskOptions, NSBezierPath, NSColor, NSGlassEffectView, NSImage, NSImageResizingMode, NSView,
    NSVisualEffectBlendingMode, NSVisualEffectMaterial, NSVisualEffectState, NSVisualEffectView, NSWindowOrderingMode,
};
use objc2_foundation::{ns_string, NSEdgeInsets, NSPoint, NSRect, NSSize, NSUserDefaults};
use objc2_quartz_core::kCACornerCurveContinuous;

use super::geometry::{Point, Rect};
use super::glide::eased;
use super::told::{Colour, Look, Shape};

/// How long a card takes to its new place, and to come or go, as in the page.
const MOVES: f64 = 0.42;
const FADES: f64 = 0.2;

/// All of it in one window.
#[derive(Default)]
pub struct Glass {
    sheets: HashMap<String, Sheet>,
    /// Of cards that are no longer there.
    leaving: Vec<Sheet>,
    look: Look,
}

/// Under one card. Places are in CSS pixels of the page.
struct Sheet {
    view: Retained<NSView>,
    /// Lies on the glass and lets it through more or less.
    veil: Retained<NSView>,
    from: Rect,
    to: Rect,
    now: Cell<Rect>,
    /// How much of it was seen when it began to come or go.
    seen: f64,
}

impl Glass {
    pub fn look(&mut self, look: &Look) {
        self.look = look.clone();
        for sheet in self.sheets.values() {
            sheet.cover(look);
        }
    }

    /// The cards are these now. `shifted`: how far the page itself has moved since, for what stays where it was on
    /// the screen. `still`: at once. Answers whether there is something to `draw`.
    pub fn change(&mut self, content: &NSView, shape: &Shape, shifted: Point, still: bool) -> bool {
        let mtm = MainThreadMarker::from(content);
        for sheet in &mut self.leaving {
            sheet.shift(shifted);
        }
        let gone = |id: &String| shape.cards.iter().all(|card| card.id != *id);
        let ids: Vec<String> = self.sheets.keys().filter(|id| gone(id)).cloned().collect();
        for mut sheet in ids.iter().filter_map(|id| self.sheets.remove(id)) {
            sheet.shift(shifted);
            self.leaving.push(sheet);
        }
        let mut changes = !self.leaving.is_empty();
        for card in &shape.cards {
            let to = card.rect();
            let sheet = self.sheets.entry(card.id.clone()).or_insert_with(|| {
                let sheet = Sheet::new(mtm, to);
                sheet.cover(&self.look);
                sheet.view.setAlphaValue(0.0);
                content.addSubview_positioned_relativeTo(&sheet.view, NSWindowOrderingMode::Below, None);
                changes = true;
                sheet
            });
            changes |= sheet.to != to;
            (sheet.from, sheet.to) = (sheet.now.get(), to);
            sheet.round(card.r);
        }
        for sheet in self.sheets.values_mut().chain(&mut self.leaving) {
            sheet.seen = sheet.view.alphaValue();
        }
        if still {
            self.let_go();
        }
        changes && !still
    }

    /// Everything where it is so long after the change, in a window that shows this part of the page. Answers
    /// whether it goes on.
    pub fn draw(&self, seconds: f64, shown: Rect) -> bool {
        let fades = (seconds / FADES).min(1.0);
        for sheet in self.sheets.values() {
            sheet.put(eased(seconds / MOVES), shown);
            sheet.view.setAlphaValue(sheet.seen + (1.0 - sheet.seen) * fades);
        }
        for sheet in &self.leaving {
            sheet.put(1.0, shown);
            sheet.view.setAlphaValue(sheet.seen * (1.0 - fades));
        }
        seconds < MOVES
    }

    /// What is gone has faded by now, so the window needs no room for it.
    pub fn has_faded(&self, seconds: f64) -> bool {
        !self.leaving.is_empty() && seconds >= FADES
    }

    pub fn is_leaving(&self) -> bool {
        !self.leaving.is_empty()
    }

    pub fn let_go(&mut self) {
        for sheet in self.leaving.drain(..) {
            sheet.view.removeFromSuperview();
        }
    }
}

impl Sheet {
    fn new(mtm: MainThreadMarker, at: Rect) -> Self {
        let veil = NSView::new(mtm);
        veil.setWantsLayer(true);
        let view = if has_glass() {
            let glass = NSGlassEffectView::new(mtm);
            glass.setContentView(Some(&veil));
            Retained::into_super(glass)
        } else {
            let effect = NSVisualEffectView::new(mtm);
            effect.setMaterial(NSVisualEffectMaterial::Popover);
            effect.setBlendingMode(NSVisualEffectBlendingMode::BehindWindow);
            // The app is hardly ever the one in front, and the glass is to look awake all the same.
            effect.setState(NSVisualEffectState::Active);
            veil.setFrame(effect.bounds());
            veil.setAutoresizingMask(
                NSAutoresizingMaskOptions::ViewWidthSizable | NSAutoresizingMaskOptions::ViewHeightSizable,
            );
            effect.addSubview(&veil);
            Retained::into_super(effect)
        };
        Self {
            view,
            veil,
            from: at,
            to: at,
            now: Cell::new(at),
            seen: 0.0,
        }
    }

    /// So far on its way.
    fn put(&self, part: f64, shown: Rect) {
        let between = |from: f64, to: f64| from + (to - from) * part;
        let (w, h) = (between(self.from.w, self.to.w), between(self.from.h, self.to.h));
        let (x, y) = (between(self.from.x, self.to.x), between(self.from.y, self.to.y));
        self.now.set(Rect::new(x, y, w, h));
        let at = NSPoint::new(x - shown.x, shown.bottom() - y - h);
        self.view.setFrame(NSRect::new(at, NSSize::new(w, h)));
    }

    /// Stays where it is on the screen while the page moves.
    fn shift(&mut self, by: Point) {
        let now = self.now.get();
        let there = Rect::new(now.x + by.x, now.y + by.y, now.w, now.h);
        self.now.set(there);
        (self.from, self.to) = (there, there);
    }

    fn round(&self, radius: f64) {
        let layer = self.veil.layer();
        if let Some(glass) = self.view.downcast_ref::<NSGlassEffectView>() {
            glass.setCornerRadius(radius);
            if let Some(layer) = &layer {
                // SAFETY: a name Core Animation has.
                layer.setCornerCurve(unsafe { kCACornerCurveContinuous });
            }
        } else if let Some(effect) = self.view.downcast_ref::<NSVisualEffectView>() {
            effect.setMaskImage(Some(&rounded(radius)));
        }
        if let Some(layer) = layer {
            layer.setCornerRadius(radius);
        }
    }

    /// How much shows through, as the page has it where it draws the glass itself. Not with the tint glass has: in
    /// a window that is not the one in front, more of that makes it grey and not more solid.
    fn cover(&self, look: &Look) {
        let (red, green, blue) = if is_dark(look) {
            (0.125, 0.133, 0.173)
        } else {
            (1.0, 1.0, 1.0)
        };
        let solid = 1.0 - look.clear / 100.0 * 0.75;
        let colour = NSColor::colorWithSRGBRed_green_blue_alpha(red, green, blue, solid);
        if let Some(layer) = self.veil.layer() {
            layer.setBackgroundColor(Some(&colour.CGColor()));
        }
    }
}

/// A build for development can be told to use the older kind, to look at it.
fn has_glass() -> bool {
    let older = cfg!(debug_assertions) && std::env::var_os("THINGPRISM_BOARD_OLD_GLASS").is_some();
    objc2::available!(macos = 26.0) && !older
}

/// A black square with round corners that can be pulled to any size.
fn rounded(radius: f64) -> Retained<NSImage> {
    let side = 2.0 * radius + 1.0;
    let draws = RcBlock::new(move |rect: NSRect| {
        NSColor::blackColor().set();
        NSBezierPath::bezierPathWithRoundedRect_xRadius_yRadius(rect, radius, radius).fill();
        Bool::YES
    });
    let image = NSImage::imageWithSize_flipped_drawingHandler(NSSize::new(side, side), false, &draws);
    image.setCapInsets(NSEdgeInsets {
        top: radius,
        left: radius,
        bottom: radius,
        right: radius,
    });
    image.setResizingMode(NSImageResizingMode::Stretch);
    image
}

/// The appearance of the app follows the choice in our settings; the board has one of its own, or the system's.
pub fn is_dark(look: &Look) -> bool {
    match look.colour {
        Colour::Light => false,
        Colour::Dark => true,
        Colour::Auto => NSUserDefaults::standardUserDefaults()
            .stringForKey(ns_string!("AppleInterfaceStyle"))
            .is_some_and(|style| style.to_string() == "Dark"),
    }
}
