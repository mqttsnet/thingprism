//! The board and the glance on macOS: a panel of ours that takes the page's web view out of its own window.
//!
//! A window of Tauri would do nearly everything, but not the one thing that matters most: a click on it brings the
//! app to the front and takes the keyboard from whoever is writing. Only an `NSPanel` can be used without that. So
//! Tauri makes a window that is never shown, with the page and its few commands, and the page's view is moved
//! into the panel. Everything here runs on the main thread.
//!
//! The glass is the system's own, one view per card under the see-through page: `NSGlassEffectView` from macOS 26
//! on, `NSVisualEffectView` before.

use std::cell::{Cell, OnceCell, RefCell};
use std::collections::HashMap;
use std::ffi::c_void;
use std::rc::Rc;
use std::sync::mpsc;

use block2::RcBlock;
use objc2::rc::Retained;
use objc2::runtime::{AnyObject, NSObject, NSObjectProtocol};
use objc2::{define_class, msg_send, sel, AnyThread, DefinedClass, MainThreadMarker, MainThreadOnly, Message};
use objc2_app_kit::{
    NSAppearance, NSAppearanceCustomization, NSAppearanceNameAqua, NSAppearanceNameDarkAqua,
    NSApplicationDidChangeScreenParametersNotification, NSAutoresizingMaskOptions, NSBackingStoreType, NSBezierPath,
    NSColor, NSEvent, NSEventModifierFlags, NSEventType, NSFloatingWindowLevel, NSGlassEffectView, NSImage,
    NSImageResizingMode, NSNormalWindowLevel, NSPanel, NSPopUpMenuWindowLevel, NSScreen, NSTrackingArea,
    NSTrackingAreaOptions, NSView, NSVisualEffectBlendingMode, NSVisualEffectMaterial, NSVisualEffectState,
    NSVisualEffectView, NSWindow, NSWindowAnimationBehavior, NSWindowCollectionBehavior, NSWindowOrderingMode,
    NSWindowStyleMask, NSWorkspace,
};
use objc2_foundation::{
    ns_string, NSDistributedNotificationCenter, NSEdgeInsets, NSNotification, NSNotificationCenter, NSNumber,
    NSOperationQueue, NSPoint, NSProcessInfo, NSRect, NSRunLoop, NSRunLoopCommonModes, NSSize, NSString, NSTimer,
    NSUserDefaults,
};
use objc2_quartz_core::{kCACornerCurveContinuous, CACurrentMediaTime, CADisplayLink};
use objc2_web_kit::WKWebView;
use tauri::{AppHandle, WebviewWindow};

use super::geometry::{Point, Rect, Screen};
use super::glide::eased;
use super::told::{Colour, Look, Shape};
use super::{widgets, Able, Part};

/// As large as what it lies in.
const FILLS: NSAutoresizingMaskOptions =
    NSAutoresizingMaskOptions::ViewWidthSizable.union(NSAutoresizingMaskOptions::ViewHeightSizable);

/// What glass draws around itself: a fine edge and a little shadow.
const EDGE: f64 = 6.0;

/// How long a card takes to its new place, as in the page.
const CARD_MOVES: f64 = 0.42;
const COMES: f64 = 0.18;
const GOES: f64 = 0.22;

pub fn able(_app: &AppHandle) -> Able {
    Able {
        board: true,
        glance: true,
        glass: true,
        widgets: widgets::available(),
        click_through: true,
        beside: true,
    }
}

/// macOS counts from the lower left corner of the first screen upwards, everybody else downwards.
fn turned(mtm: MainThreadMarker, rect: NSRect) -> Rect {
    let height = NSScreen::screens(mtm)
        .firstObject()
        .map_or(0.0, |screen| screen.frame().size.height);
    Rect::new(
        rect.origin.x,
        height - rect.origin.y - rect.size.height,
        rect.size.width,
        rect.size.height,
    )
}

fn turned_back(mtm: MainThreadMarker, rect: Rect) -> NSRect {
    let same = NSRect::new(NSPoint::new(rect.x, rect.y), NSSize::new(rect.w, rect.h));
    let turned = turned(mtm, same);
    NSRect::new(NSPoint::new(turned.x, turned.y), same.size)
}

/// The panel says when the pointer comes and goes.
pub const HEARS_POINTER: bool = true;

/// A program that fills the screen has a desktop of its own, and the system knows whether the board goes there
/// (`Surface::look`).
pub fn is_covered(_app: &AppHandle, _at: Rect) -> bool {
    false
}

fn main_thread() -> MainThreadMarker {
    MainThreadMarker::new().expect("the board lives on the main thread")
}

/// The first one is the one with the menu bar.
pub fn screens(_app: &AppHandle) -> Vec<Screen> {
    let mtm = main_thread();
    NSScreen::screens(mtm)
        .iter()
        .map(|screen| Screen {
            id: name_of(&screen),
            whole: turned(mtm, screen.frame()),
            visible: turned(mtm, screen.visibleFrame()),
            unit: 1.0,
        })
        .collect()
}

#[link(name = "ColorSync", kind = "framework")]
unsafe extern "C" {
    fn CGDisplayCreateUUIDFromDisplayID(display: u32) -> *const c_void;
}

#[link(name = "CoreFoundation", kind = "framework")]
unsafe extern "C" {
    fn CFUUIDCreateString(allocator: *const c_void, uuid: *const c_void) -> *mut NSString;
    fn CFRelease(object: *const c_void);
}

/// What macOS itself calls a screen when it remembers something about it.
fn name_of(screen: &NSScreen) -> String {
    let number = screen
        .deviceDescription()
        .objectForKey(ns_string!("NSScreenNumber"))
        .and_then(|number| number.downcast::<NSNumber>().ok())
        .map(|number| number.as_u32());
    let uuid = number.and_then(|number| {
        // SAFETY: both functions give an object we own, or none; a string of Core Foundation is one of Foundation.
        unsafe {
            let uuid = CGDisplayCreateUUIDFromDisplayID(number);
            if uuid.is_null() {
                return None;
            }
            let text = Retained::from_raw(CFUUIDCreateString(std::ptr::null(), uuid));
            CFRelease(uuid);
            text.map(|text| text.to_string())
        }
    });
    uuid.unwrap_or_else(|| screen.localizedName().to_string())
}

pub fn pointer(_app: &AppHandle) -> Point {
    let at = turned(main_thread(), NSRect::new(NSEvent::mouseLocation(), NSSize::ZERO));
    Point { x: at.x, y: at.y }
}

/// The left button is down, wherever the pointer is.
pub fn holds(_app: &AppHandle) -> bool {
    NSEvent::pressedMouseButtons() & 1 == 1
}

/// Reduce motion, in the settings of the system.
pub fn prefers_stillness() -> bool {
    NSWorkspace::sharedWorkspace().accessibilityDisplayShouldReduceMotion()
}

/// The library for the icon tells its place in the pixels of the screen it is on.
pub fn icon_rect(_app: &AppHandle, rect: &tauri::Rect) -> Rect {
    let mtm = main_thread();
    let screens: Vec<_> = NSScreen::screens(mtm)
        .iter()
        .map(|screen| (turned(mtm, screen.frame()), screen.backingScaleFactor()))
        .collect();
    let (at, size) = (rect.position.to_physical::<f64>(1.0), rect.size.to_physical::<f64>(1.0));
    in_points(Rect::new(at.x, at.y, size.width, size.height), &screens)
}

fn in_points(pixels: Rect, screens: &[(Rect, f64)]) -> Rect {
    let with = |scale: f64| Rect::new(pixels.x / scale, pixels.y / scale, pixels.w / scale, pixels.h / scale);
    screens
        .iter()
        .map(|(whole, scale)| (whole, with(*scale)))
        .find(|(whole, rect)| whole.holds(rect.centre()))
        .map_or(pixels, |(_, rect)| rect)
}

/// What the panel tells about.
pub enum Heard {
    /// The pointer is over it, or no longer.
    Over(bool),
    /// Escape, or the keyboard went to somebody else.
    Left,
}

type Hears = Box<dyn Fn(Heard)>;

struct PanelIvars {
    /// The glance takes the keyboard while it is kept open; the board never does.
    keys: Cell<bool>,
    /// The truth is asked for: whether it has the keyboard.
    asked: Cell<bool>,
    /// Where a drag begins: the system wants the press that started it.
    pressed: RefCell<Option<Retained<NSEvent>>>,
    /// The page knows that the button was let go since.
    released: Cell<bool>,
    hears: OnceCell<Hears>,
}

define_class!(
    // SAFETY: NSPanel has no rules for subclasses that are broken here, and there is no Drop.
    #[unsafe(super(NSPanel, NSWindow))]
    #[thread_kind = MainThreadOnly]
    #[name = "ThingPrismPanel"]
    #[ivars = PanelIvars]
    struct Panel;

    impl Panel {
        #[unsafe(method(canBecomeKeyWindow))]
        fn can_become_key(&self) -> bool {
            self.ivars().keys.get()
        }

        /// Who asks is WebKit: a page follows the pointer only while its window has the keyboard, or says so. The
        /// keyboard goes where the application says (`NSApplication.keyWindow`), and that is not this one.
        #[unsafe(method(isKeyWindow))]
        fn is_key(&self) -> bool {
            // SAFETY: the method of the class above.
            !self.ivars().asked.get() || unsafe { msg_send![super(self), isKeyWindow] }
        }

        #[unsafe(method(canBecomeMainWindow))]
        fn can_become_main(&self) -> bool {
            false
        }

        /// It is put where it belongs, and what is under the menu bar then is the clear margin around the cards.
        #[unsafe(method(constrainFrameRect:toScreen:))]
        fn constrain(&self, frame: NSRect, _screen: Option<&NSScreen>) -> NSRect {
            frame
        }

        #[unsafe(method(sendEvent:))]
        fn send_event(&self, event: &NSEvent) {
            match event.r#type() {
                // The menu of a web page (Reload, Inspect) has no place here.
                NSEventType::RightMouseDown | NSEventType::RightMouseUp => return,
                NSEventType::LeftMouseDown if event.modifierFlags().contains(NSEventModifierFlags::Control) => return,
                NSEventType::LeftMouseDown => {
                    *self.ivars().pressed.borrow_mut() = Some(event.retain());
                    self.ivars().released.set(false);
                }
                NSEventType::LeftMouseUp => self.ivars().released.set(true),
                _ => {}
            }
            // SAFETY: the method of the class above, with what it was called with.
            let _: () = unsafe { msg_send![super(self), sendEvent: event] };
        }

        #[unsafe(method(resignKeyWindow))]
        fn resign_key(&self) {
            // SAFETY: as above.
            let _: () = unsafe { msg_send![super(self), resignKeyWindow] };
            self.tell(Heard::Left);
        }

        #[unsafe(method(cancelOperation:))]
        fn cancel_operation(&self, _sender: Option<&AnyObject>) {
            self.tell(Heard::Left);
        }

        #[unsafe(method(mouseEntered:))]
        fn mouse_entered(&self, _event: &NSEvent) {
            self.tell(Heard::Over(true));
        }

        #[unsafe(method(mouseExited:))]
        fn mouse_exited(&self, _event: &NSEvent) {
            self.tell(Heard::Over(false));
        }
    }
);

impl Panel {
    fn new(mtm: MainThreadMarker) -> Retained<Self> {
        let this = Self::alloc(mtm).set_ivars(PanelIvars {
            keys: Cell::new(false),
            asked: Cell::new(false),
            pressed: RefCell::default(),
            released: Cell::new(true),
            hears: OnceCell::new(),
        });
        // SAFETY: the initialiser of NSWindow, on the main thread.
        unsafe {
            msg_send![super(this),
                initWithContentRect: NSRect::new(NSPoint::ZERO, NSSize::new(10.0, 10.0)),
                styleMask: NSWindowStyleMask::Borderless | NSWindowStyleMask::NonactivatingPanel,
                backing: NSBackingStoreType::Buffered,
                defer: false,
            ]
        }
    }

    fn tell(&self, heard: Heard) {
        if let Some(hears) = self.ivars().hears.get() {
            hears(heard);
        }
    }
}

/// Gets the time of the picture that comes next; false: no more.
type Draws = Box<dyn FnMut(f64) -> bool>;

struct PicturesIvars {
    draws: RefCell<Option<Draws>>,
}

define_class!(
    // SAFETY: NSObject has no rules for subclasses, and there is no Drop.
    #[unsafe(super(NSObject))]
    #[thread_kind = MainThreadOnly]
    #[name = "ThingPrismPictures"]
    #[ivars = PicturesIvars]
    struct Pictures;

    impl Pictures {
        #[unsafe(method(picture:))]
        fn picture(&self, clock: &AnyObject) {
            let time = clock
                .downcast_ref::<CADisplayLink>()
                .map_or_else(CACurrentMediaTime, |link| link.targetTimestamp());
            // Taken out while it draws: what it does may end this or begin another.
            let Some(mut draws) = self.ivars().draws.borrow_mut().take() else {
                return;
            };
            if draws(time) {
                *self.ivars().draws.borrow_mut() = Some(draws);
            } else {
                // SAFETY: a display link and a timer both have this method; they let go of us then.
                let _: () = unsafe { msg_send![clock, invalidate] };
            }
        }
    }

    unsafe impl NSObjectProtocol for Pictures {}
);

/// Calls `draws` once for every picture of the screen the panel is on, until it says false.
fn with_every_picture(panel: &NSWindow, draws: impl FnMut(f64) -> bool + 'static) {
    let mtm = MainThreadMarker::from(panel);
    let pictures = Pictures::alloc(mtm).set_ivars(PicturesIvars {
        draws: RefCell::new(Some(Box::new(draws))),
    });
    // SAFETY: the initialiser of NSObject.
    let pictures: Retained<Pictures> = unsafe { msg_send![super(pictures), init] };
    // SAFETY: the target has the method, which takes the clock.
    unsafe {
        let run_loop = NSRunLoop::mainRunLoop();
        if objc2::available!(macos = 14.0) {
            // The clock of the screen and not of the window: that one stands still while the window is covered.
            let Some(screen) = panel.screen().or_else(|| NSScreen::mainScreen(mtm)) else {
                return;
            };
            let link = screen.displayLinkWithTarget_selector(&pictures, sel!(picture:));
            link.addToRunLoop_forMode(&run_loop, NSRunLoopCommonModes);
        } else {
            let timer = NSTimer::timerWithTimeInterval_target_selector_userInfo_repeats(
                1.0 / 120.0,
                &pictures,
                sel!(picture:),
                None,
                true,
            );
            run_loop.addTimer_forMode(&timer, NSRunLoopCommonModes);
        }
    }
}

/// One of the two windows.
pub struct Surface {
    /// Never shown; it owns the page and what the page may do.
    host: WebviewWindow,
    panel: Retained<Panel>,
    web: Retained<WKWebView>,
    part: Part,
    glass: Rc<RefCell<HashMap<String, Glass>>>,
    look: RefCell<Look>,
    /// How large the page is, and the part of it the panel shows (`Shape::needed`).
    page: Cell<NSSize>,
    part_shown: Cell<Rect>,
    window: Movement,
    cards: Movement,
    fade: Movement,
}

/// Counts what moves: a newer movement ends the older one.
#[derive(Clone, Default)]
struct Movement(Rc<Cell<u64>>);

impl Movement {
    fn end(&self) -> u64 {
        self.0.set(self.0.get() + 1);
        self.0.get()
    }

    /// Calls `draws` with the seconds since now for every picture, until it says false.
    fn begin(&self, panel: &NSWindow, mut draws: impl FnMut(f64) -> bool + 'static) {
        let (current, number, begun) = (self.0.clone(), self.end(), CACurrentMediaTime());
        with_every_picture(panel, move |time| {
            current.get() == number && draws((time - begun).max(0.0))
        });
    }
}

/// The glass under one card: where it was, where it goes and where it is, in CSS pixels of the page.
struct Glass {
    view: Retained<NSView>,
    /// Lies on the glass and lets it through more or less.
    veil: Retained<NSView>,
    from: Rect,
    to: Rect,
    now: Cell<Rect>,
}

impl Glass {
    /// So far on its way, in a window that shows this part of the page.
    fn put(&self, part: f64, shown: Rect) {
        let between = |from: f64, to: f64| from + (to - from) * part;
        let (w, h) = (between(self.from.w, self.to.w), between(self.from.h, self.to.h));
        let (x, y) = (between(self.from.x, self.to.x), between(self.from.y, self.to.y));
        self.now.set(Rect::new(x, y, w, h));
        let at = NSPoint::new(x - shown.x, shown.bottom() - y - h);
        self.view.setFrame(NSRect::new(at, NSSize::new(w, h)));
    }
}

impl Surface {
    pub fn new(host: WebviewWindow, part: Part, hears: impl Fn(Heard) + Send + 'static) -> Result<Self, String> {
        let mtm = MainThreadMarker::new().ok_or("not on the main thread")?;
        let panel = Panel::new(mtm);
        let _ = panel.ivars().hears.set(Box::new(hears));
        // SAFETY: we keep it ourselves.
        unsafe { panel.setReleasedWhenClosed(false) };
        panel.setOpaque(false);
        panel.setBackgroundColor(Some(&NSColor::clearColor()));
        panel.setHasShadow(false);
        panel.setHidesOnDeactivate(false);
        // 隐藏 ThingPrism hides its windows; the board is there because nobody looks at those.
        panel.setCanHide(false);
        panel.setExcludedFromWindowsMenu(true);
        panel.setAnimationBehavior(NSWindowAnimationBehavior::None);
        panel.setAlphaValue(0.0);
        let web = take_page(&host, &panel)?;
        let surface = Self {
            host,
            panel,
            web,
            part,
            glass: Rc::default(),
            look: RefCell::default(),
            page: Cell::new(NSSize::ZERO),
            part_shown: Cell::default(),
            window: Movement::default(),
            cards: Movement::default(),
            fade: Movement::default(),
        };
        surface.look(&Look::default());
        Ok(surface)
    }

    pub fn page(&self) -> &WebviewWindow {
        &self.host
    }

    pub fn is_shown(&self) -> bool {
        self.panel.isVisible()
    }

    /// Where the page lies, from the upper left corner of the first screen, with what is not shown of it.
    pub fn frame(&self) -> Rect {
        let panel = turned(MainThreadMarker::from(&*self.panel), self.panel.frame());
        self.page_of(Point { x: panel.x, y: panel.y })
    }

    fn page_of(&self, panel: Point) -> Rect {
        let (shown, page) = (self.part_shown.get(), self.page.get());
        Rect::new(panel.x - shown.x, panel.y - shown.y, page.width, page.height)
    }

    /// How it looks and whom it lets through.
    pub fn look(&self, look: &Look) {
        let board = self.part == Part::Board;
        self.panel.setCollectionBehavior(
            NSWindowCollectionBehavior::CanJoinAllSpaces
                | NSWindowCollectionBehavior::Stationary
                | NSWindowCollectionBehavior::IgnoresCycle
                | if board && look.hide_in_full_screen {
                    NSWindowCollectionBehavior::FullScreenNone
                } else {
                    NSWindowCollectionBehavior::FullScreenAuxiliary
                },
        );
        self.panel.setLevel(match (board, look.top) {
            (false, _) => NSPopUpMenuWindowLevel,
            (true, true) => NSFloatingWindowLevel,
            (true, false) => NSNormalWindowLevel,
        });
        // Said once at least, a window takes the clicks beside its cards too.
        let through = board && look.click_through;
        if self.panel.ignoresMouseEvents() != through {
            self.panel.setIgnoresMouseEvents(through);
        }
        let dark = is_dark(look);
        // SAFETY: two names AppKit has.
        let name = unsafe {
            if dark {
                NSAppearanceNameDarkAqua
            } else {
                NSAppearanceNameAqua
            }
        };
        self.panel.setAppearance(NSAppearance::appearanceNamed(name).as_deref());
        for glass in self.glass.borrow().values() {
            cover(&glass.veil, look, dark);
        }
        *self.look.borrow_mut() = look.clone();
    }

    /// The page is this large and lies there; the glass goes where the cards are, as the page lets them go there.
    /// `still`: at once.
    pub fn lay(&self, shape: &Shape, frame: Rect, still: bool) {
        let mtm = MainThreadMarker::from(&*self.panel);
        self.window.end();
        let shown = shape.needed(EDGE);
        self.part_shown.set(shown);
        self.page.set(NSSize::new(shape.w, shape.h));
        let panel = Rect::new(frame.x + shown.x, frame.y + shown.y, shown.w, shown.h);
        let panel = turned_back(mtm, panel);
        if self.panel.frame() != panel {
            self.panel.setFrame_display(panel, true);
        }
        let page = NSRect::new(NSPoint::new(-shown.x, shown.bottom() - shape.h), self.page.get());
        if self.web.frame() != page {
            self.web.setFrame(page);
        }
        let Some(content) = self.panel.contentView() else {
            return;
        };
        let look = self.look.borrow().clone();
        let mut glass = self.glass.borrow_mut();
        glass.retain(|id, old| {
            let stays = shape.cards.iter().any(|card| card.id == *id);
            if !stays {
                old.view.removeFromSuperview();
            }
            stays
        });
        let mut moves = false;
        for card in &shape.cards {
            let to = card.rect();
            if let Some(known) = glass.get_mut(&card.id) {
                if known.to != to {
                    known.from = known.now.get();
                    known.to = to;
                    moves = true;
                }
                round(&known.view, &known.veil, card.r);
                continue;
            }
            let (view, veil) = new_glass(mtm);
            round(&view, &veil, card.r);
            cover(&veil, &look, is_dark(&look));
            content.addSubview_positioned_relativeTo(&view, NSWindowOrderingMode::Below, None);
            glass.insert(
                card.id.clone(),
                Glass {
                    view,
                    veil,
                    from: to,
                    to,
                    now: Cell::new(to),
                },
            );
        }
        let begins = if moves && !still && self.is_shown() { 0.0 } else { 1.0 };
        for glass in glass.values() {
            glass.put(begins, shown);
        }
        drop(glass);
        if begins < 1.0 {
            let glass = self.glass.clone();
            self.cards.begin(&self.panel, move |seconds| {
                let part = seconds / CARD_MOVES;
                for glass in glass.borrow().values() {
                    glass.put(eased(part), shown);
                }
                part < 1.0
            });
        } else {
            self.cards.end();
        }
    }

    /// Moves the page there, and so the window.
    pub fn move_to(&self, at: Point) {
        let mtm = MainThreadMarker::from(&*self.panel);
        let shown = self.part_shown.get();
        let panel = Rect::new(at.x + shown.x, at.y + shown.y, shown.w, shown.h);
        self.panel.setFrameOrigin(turned_back(mtm, panel).origin);
    }

    /// Shows it without bringing the app to the front.
    pub fn show(&self, still: bool) {
        self.panel.orderFrontRegardless();
        self.fade_to(1.0, if still { 0.0 } else { COMES });
    }

    pub fn hide(&self, at_once: bool) {
        self.fade_to(0.0, if at_once { 0.0 } else { GOES });
    }

    fn fade_to(&self, to: f64, takes: f64) {
        let (panel, from) = (self.panel.clone(), self.panel.alphaValue());
        let draws = move |seconds: f64| {
            let part = if takes > 0.0 { (seconds / takes).min(1.0) } else { 1.0 };
            panel.setAlphaValue(from + (to - from) * part);
            if part >= 1.0 && to <= 0.0 {
                panel.orderOut(None);
            }
            part < 1.0
        };
        if takes > 0.0 {
            self.fade.begin(&self.panel, draws);
        } else {
            self.fade.end();
            draws(0.0);
        }
    }

    /// The glance has the keyboard while it is kept open: Escape closes it, Tab goes through its buttons. The
    /// app does not come to the front by that, as with the menus of the menu bar.
    pub fn keys(&self, takes: bool) {
        if self.panel.ivars().keys.replace(takes) != takes && takes {
            self.panel.ivars().asked.set(true);
            self.panel.makeKeyWindow();
            self.panel.ivars().asked.set(false);
            self.panel.makeFirstResponder(Some(&self.web));
        }
    }

    /// The system moves the window with the pointer until the button is let go: nothing of ours is as close to it.
    pub fn drag(&self, _pointer: Point) {
        self.window.end();
        let pressed = self.panel.ivars().pressed.borrow().clone();
        if let Some(pressed) = pressed {
            self.panel.performWindowDragWithEvent(&pressed);
        }
    }

    /// Where the page is with the pointer there. The app hears of a movement only after it was seen, so this is
    /// worked out from where the window was taken hold of.
    pub fn follow(&self, pointer: Point) -> Rect {
        let Some(pressed) = self.panel.ivars().pressed.borrow().clone() else {
            return self.frame();
        };
        let grip = pressed.locationInWindow();
        self.page_of(Point {
            x: pointer.x - grip.x,
            y: pointer.y - (self.part_shown.get().h - grip.y),
        })
    }

    /// The button was let go. The system keeps that to itself after a drag, and to the page it would stay down: the
    /// next press would be none.
    pub fn release(&self) {
        if self.panel.ivars().released.replace(true) {
            return;
        }
        let at = self.panel.convertPointFromScreen(NSEvent::mouseLocation());
        let up = NSEvent::mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure(
            NSEventType::LeftMouseUp,
            at,
            NSEventModifierFlags::empty(),
            NSProcessInfo::processInfo().systemUptime(),
            self.panel.windowNumber(),
            None,
            0,
            1,
            0.0,
        );
        if let Some(up) = up {
            self.web.mouseUp(&up);
        }
    }

    /// Calls `draws` with the seconds since now for every picture, until it says false or something else moves
    /// the window.
    pub fn animate(&self, draws: impl FnMut(f64) -> bool + 'static) {
        self.window.begin(&self.panel, draws);
    }
}

impl Drop for Surface {
    fn drop(&mut self) {
        for movement in [&self.window, &self.cards, &self.fade] {
            movement.end();
        }
        self.panel.orderOut(None);
        self.panel.setContentView(None);
        self.panel.close();
        let _ = self.host.destroy();
    }
}

/// Moves the page's view from Tauri's window into the panel.
fn take_page(host: &WebviewWindow, panel: &Retained<Panel>) -> Result<Retained<WKWebView>, String> {
    let (tell, hear) = mpsc::channel();
    host.with_webview(move |web| {
        let _ = tell.send(web.inner() as usize);
    })
    .map_err(|error| error.to_string())?;
    let web = hear.try_recv().map_err(|error| error.to_string())? as *mut WKWebView;
    // SAFETY: Tauri gives the view of this window, which lives as long as the window; we are on its thread.
    let web = unsafe { Retained::retain(web) }.ok_or("the page has no view")?;
    let content = NSView::new(MainThreadMarker::from(&**panel));
    content.setWantsLayer(true);
    panel.setContentView(Some(&content));
    web.setAutoresizingMask(FILLS);
    web.setFrame(content.bounds());
    content.addSubview(&web);
    follow_pointer(&content, panel);
    // WebKit follows the pointer everywhere only for somebody whose scroll bars are always there, and else in the
    // window with the keyboard. Whoever hears of it for WebKit is told here too.
    let hears = web
        .trackingAreas()
        .iter()
        .find(|area| area.options().contains(NSTrackingAreaOptions::MouseMoved))
        .and_then(|area| area.owner());
    match hears {
        Some(hears) => follow_pointer(&web, &hears),
        None => follow_pointer(&web, &web),
    }
    Ok(web)
}

fn follow_pointer(view: &NSView, tells: &AnyObject) {
    // SAFETY: the owner has the methods for the pointer: it is a responder, or WebKit gave it for that.
    let area = unsafe {
        NSTrackingArea::initWithRect_options_owner_userInfo(
            NSTrackingArea::alloc(),
            NSRect::ZERO,
            NSTrackingAreaOptions::MouseEnteredAndExited
                | NSTrackingAreaOptions::MouseMoved
                | NSTrackingAreaOptions::ActiveAlways
                | NSTrackingAreaOptions::InVisibleRect,
            Some(tells),
            None,
        )
    };
    view.addTrackingArea(&area);
}

/// Glass, and the veil in it.
fn new_glass(mtm: MainThreadMarker) -> (Retained<NSView>, Retained<NSView>) {
    let veil = NSView::new(mtm);
    veil.setWantsLayer(true);
    if has_glass() {
        let glass = NSGlassEffectView::new(mtm);
        glass.setContentView(Some(&veil));
        return (Retained::into_super(glass), veil);
    }
    let effect = NSVisualEffectView::new(mtm);
    effect.setMaterial(NSVisualEffectMaterial::Popover);
    effect.setBlendingMode(NSVisualEffectBlendingMode::BehindWindow);
    // The app is hardly ever the one in front, and the glass is to look awake all the same.
    effect.setState(NSVisualEffectState::Active);
    veil.setFrame(effect.bounds());
    veil.setAutoresizingMask(FILLS);
    effect.addSubview(&veil);
    (Retained::into_super(effect), veil)
}

/// A build for development can be told to use the older kind, to look at it.
fn has_glass() -> bool {
    let older = cfg!(debug_assertions) && std::env::var_os("THINGPRISM_BOARD_OLD_GLASS").is_some();
    objc2::available!(macos = 26.0) && !older
}

fn round(view: &NSView, veil: &NSView, radius: f64) {
    let layer = veil.layer();
    if let Some(glass) = view.downcast_ref::<NSGlassEffectView>() {
        glass.setCornerRadius(radius);
        if let Some(layer) = &layer {
            // SAFETY: a name Core Animation has.
            layer.setCornerCurve(unsafe { kCACornerCurveContinuous });
        }
    } else if let Some(effect) = view.downcast_ref::<NSVisualEffectView>() {
        effect.setMaskImage(Some(&rounded(radius)));
    }
    if let Some(layer) = layer {
        layer.setCornerRadius(radius);
    }
}

/// A black square with round corners that can be pulled to any size.
fn rounded(radius: f64) -> Retained<NSImage> {
    let side = 2.0 * radius + 1.0;
    let draws = RcBlock::new(move |rect: NSRect| {
        NSColor::blackColor().set();
        NSBezierPath::bezierPathWithRoundedRect_xRadius_yRadius(rect, radius, radius).fill();
        objc2::runtime::Bool::YES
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

/// How much shows through, as the page has it where it draws the glass itself. Not with the tint glass has: in a
/// window that is not the one in front, more of that makes it grey and not more solid.
fn cover(veil: &NSView, look: &Look, dark: bool) {
    let (red, green, blue) = if dark { (0.125, 0.133, 0.173) } else { (1.0, 1.0, 1.0) };
    let colour = NSColor::colorWithSRGBRed_green_blue_alpha(red, green, blue, solid(look.clear));
    if let Some(layer) = veil.layer() {
        layer.setBackgroundColor(Some(&colour.CGColor()));
    }
}

fn solid(clear: f64) -> f64 {
    1.0 - clear / 100.0 * 0.75
}

/// The appearance of the app follows the choice in our settings; the board has one of its own, or the system's.
fn is_dark(look: &Look) -> bool {
    match look.colour {
        Colour::Light => false,
        Colour::Dark => true,
        Colour::Auto => NSUserDefaults::standardUserDefaults()
            .stringForKey(ns_string!("AppleInterfaceStyle"))
            .is_some_and(|style| style.to_string() == "Dark"),
    }
}

/// Calls `changed` when a screen comes, goes or changes, and when the system gets dark or light.
pub fn watch(_app: &AppHandle, changed: impl Fn() + Clone + Send + 'static) {
    let hears = |changed: Box<dyn Fn()>| RcBlock::new(move |_: std::ptr::NonNull<NSNotification>| changed());
    // SAFETY: the blocks take a notification and run on the main queue. They stay for as long as the app runs.
    unsafe {
        let main = NSOperationQueue::mainQueue();
        std::mem::forget(
            NSNotificationCenter::defaultCenter().addObserverForName_object_queue_usingBlock(
                Some(NSApplicationDidChangeScreenParametersNotification),
                None,
                Some(&main),
                &hears(Box::new(changed.clone())),
            ),
        );
        std::mem::forget(
            NSDistributedNotificationCenter::defaultCenter().addObserverForName_object_queue_usingBlock(
                Some(ns_string!("AppleInterfaceThemeChangedNotification")),
                None,
                Some(&main),
                &hears(Box::new(changed)),
            ),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_icon_is_found_on_every_screen() {
        // A display of 1x beside one of 2x, as macOS counts them in points.
        let screens = [
            (Rect::new(0.0, 0.0, 1512.0, 982.0), 2.0),
            (Rect::new(1512.0, -200.0, 2560.0, 1440.0), 1.0),
        ];
        let icon = Rect::new(1200.0, 0.0, 40.0, 37.0);
        let pixels = Rect::new(2400.0, 0.0, 80.0, 74.0);
        assert_eq!(in_points(pixels, &screens), icon);
        let icon = Rect::new(3700.0, -200.0, 40.0, 30.0);
        assert_eq!(in_points(icon, &screens), icon);
    }
}
