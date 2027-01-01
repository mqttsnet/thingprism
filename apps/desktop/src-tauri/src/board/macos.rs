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
use std::ffi::c_void;
use std::rc::Rc;
use std::sync::mpsc;
use std::time::Duration;

use block2::RcBlock;
use objc2::rc::Retained;
use objc2::runtime::{AnyObject, NSObject, NSObjectProtocol};
use objc2::{define_class, msg_send, sel, AnyThread, DefinedClass, MainThreadMarker, MainThreadOnly, Message};
use objc2_app_kit::{
    NSAppearance, NSAppearanceCustomization, NSAppearanceNameAqua, NSAppearanceNameDarkAqua,
    NSApplicationDidChangeScreenParametersNotification, NSAutoresizingMaskOptions, NSBackingStoreType, NSColor,
    NSEvent, NSEventModifierFlags, NSEventType, NSFloatingWindowLevel, NSMainMenuWindowLevel, NSNormalWindowLevel,
    NSPanel, NSPopUpMenuWindowLevel, NSScreen, NSTrackingArea, NSTrackingAreaOptions, NSView, NSWindow,
    NSWindowAnimationBehavior, NSWindowCollectionBehavior, NSWindowStyleMask, NSWorkspace,
    NSWorkspaceActiveSpaceDidChangeNotification,
};
use objc2_foundation::{
    ns_string, NSArray, NSDictionary, NSDistributedNotificationCenter, NSError, NSNotification, NSNotificationCenter,
    NSNumber, NSOperationQueue, NSPoint, NSProcessInfo, NSRect, NSRunLoop, NSRunLoopCommonModes, NSSize, NSString,
    NSTimer,
};
use objc2_quartz_core::{CACurrentMediaTime, CADisplayLink};
use objc2_web_kit::{WKContentWorld, WKWebView};
use tauri::{AppHandle, WebviewWindow};

use super::geometry::{Corner, Point, Rect, Screen};
use super::glass::{is_dark, Glass};
use super::told::{Look, Shape};
use super::{widgets, Able, Part};

/// The web view of the board is never smaller. When the window grows the page would be seen for a moment as it was
/// before, in the wrong corner; so the view keeps its size when the pill opens, and only the window changes.
const ROOM: NSSize = NSSize::new(640.0, 760.0);

/// What glass draws around itself: a fine edge and a little shadow.
const EDGE: f64 = 6.0;
/// Above the cards of the board are its buttons. Above the glance is the icon, which has to get its clicks.
const ABOVE: f64 = 24.0;

/// How long a window takes to come and to go.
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

/// Looked at again this long after another desktop came: until then the windows of both are there.
const DESKTOP_IS_THERE: Duration = Duration::from_millis(700);
/// What a window that fills a screen leaves free above: the notch.
const NOTCH: f64 = 50.0;

#[link(name = "CoreGraphics", kind = "framework")]
unsafe extern "C" {
    fn CGWindowListCopyWindowInfo(which: u32, beside: u32) -> *mut NSArray<NSDictionary<NSString>>;
    fn CGWindowLevelForKey(key: i32) -> i32;
}

/// A window on the screen: only how high it lies and where. Names would need a permission, and are nobody's business.
struct Lies {
    level: isize,
    at: Rect,
}

/// Whether a program has this screen to itself. It has a desktop of its own then, and the system lets a panel that is
/// on every desktop in there, also one that is not to be beside a full screen (macOS 27.3). So it is seen from what
/// such a desktop lacks: the menu bar and the layer with the icons.
pub fn is_covered(_app: &AppHandle, at: Rect) -> bool {
    let Some(screen) = NSScreen::screens(main_thread())
        .iter()
        .map(|screen| turned(main_thread(), screen.frame()))
        .find(|screen| screen.holds(at.centre()))
    else {
        return false;
    };
    // SAFETY: both take and give numbers; the list is ours, or none.
    let (icons, windows) = unsafe {
        const ON_SCREEN: u32 = 1;
        const DESKTOP_ICONS: i32 = 18;
        (
            CGWindowLevelForKey(DESKTOP_ICONS) as isize,
            Retained::from_raw(CGWindowListCopyWindowInfo(ON_SCREEN, 0)),
        )
    };
    let windows: Vec<Lies> = windows
        .iter()
        .flat_map(|all| all.iter())
        .filter_map(|window| lies(&window))
        .collect();
    fills(screen, icons, &windows)
}

fn lies(window: &NSDictionary<NSString>) -> Option<Lies> {
    let number = |of: &NSDictionary<NSString>, name: &str| {
        of.objectForKey(&NSString::from_str(name))
            .and_then(|number| number.downcast::<NSNumber>().ok())
            .map(|number| number.as_f64())
    };
    let at = window.objectForKey(ns_string!("kCGWindowBounds"))?;
    // SAFETY: the system gives a dictionary with names and numbers there; each number is looked at before it is used.
    let at: Retained<NSDictionary<NSString>> = unsafe { Retained::cast_unchecked(at.downcast::<NSDictionary>().ok()?) };
    Some(Lies {
        level: number(window, "kCGWindowLayer")? as isize,
        at: Rect::new(
            number(&at, "X")?,
            number(&at, "Y")?,
            number(&at, "Width")?,
            number(&at, "Height")?,
        ),
    })
}

fn fills(screen: Rect, icons: isize, windows: &[Lies]) -> bool {
    let mut here = windows.iter().filter(|window| screen.holds(window.at.centre()));
    let is_desktop = here
        .clone()
        .any(|window| window.level == icons || window.level == NSMainMenuWindowLevel);
    // Two that share the screen both reach from its upper edge to the lower one.
    let reaches = |window: &Lies| {
        window.level == NSNormalWindowLevel
            && window.at.y <= screen.y + NOTCH
            && window.at.bottom() >= screen.bottom() - 1.0
    };
    !is_desktop && here.any(reaches)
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
    shown: Cell<bool>,
    glass: RefCell<Glass>,
    /// What was set last, so that new numbers alone set nothing: how it looks and whether it is dark, and how it lies.
    looks: RefCell<Option<(Look, bool)>>,
    lies: RefCell<Option<(Shape, Rect, Corner)>>,
    /// The shape the page gave itself, and the part of it the panel shows (`Shape::needed`).
    shape: Cell<NSSize>,
    part_shown: Cell<Rect>,
    /// How large the web view is, and on which corner of it the page hangs its cards.
    room: Cell<NSSize>,
    side: Cell<Corner>,
    /// The page is not looked at until it has drawn itself again.
    paints: Movement,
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
            shown: Cell::new(false),
            glass: RefCell::default(),
            looks: RefCell::default(),
            lies: RefCell::default(),
            shape: Cell::new(NSSize::ZERO),
            part_shown: Cell::default(),
            room: Cell::new(if part == Part::Board { ROOM } else { NSSize::ZERO }),
            side: Cell::default(),
            paints: Movement::default(),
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

    /// Not while it fades away: who wants it then has to show it again.
    pub fn is_shown(&self) -> bool {
        self.shown.get()
    }

    /// Where the page lies, from the upper left corner of the first screen, with what is not shown of it.
    pub fn frame(&self) -> Rect {
        let panel = turned(MainThreadMarker::from(&*self.panel), self.panel.frame());
        self.page_of(Point { x: panel.x, y: panel.y })
    }

    fn page_of(&self, panel: Point) -> Rect {
        let (shown, shape) = (self.part_shown.get(), self.shape.get());
        Rect::new(panel.x - shown.x, panel.y - shown.y, shape.width, shape.height)
    }

    /// How it looks and whom it lets through.
    pub fn look(&self, look: &Look) {
        let next = (look.clone(), is_dark(look));
        if self.looks.borrow().as_ref() == Some(&next) {
            return;
        }
        let board = self.part == Part::Board;
        self.panel.setCollectionBehavior(
            NSWindowCollectionBehavior::CanJoinAllSpaces
                | NSWindowCollectionBehavior::Stationary
                | NSWindowCollectionBehavior::IgnoresCycle
                | if board && look.hide_in_full_screen {
                    // Not enough, see `is_covered`.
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
        // SAFETY: two names AppKit has.
        let name = unsafe {
            if next.1 {
                NSAppearanceNameDarkAqua
            } else {
                NSAppearanceNameAqua
            }
        };
        self.panel.setAppearance(NSAppearance::appearanceNamed(name).as_deref());
        self.glass.borrow_mut().look(look);
        *self.looks.borrow_mut() = Some(next);
    }

    /// The page is this large and lies there; the glass goes where the cards are, as the page lets them go there.
    /// `still`: at once.
    pub fn lay(self: &Rc<Self>, shape: &Shape, frame: Rect, side: Corner, still: bool) {
        let Some(content) = self.panel.contentView() else {
            return;
        };
        let next = (shape.clone(), frame, side);
        if self.lies.borrow().as_ref() == Some(&next) && self.frame() == frame {
            return;
        }
        *self.lies.borrow_mut() = Some(next);
        self.window.end();
        let (before, still) = (self.frame(), still || !self.is_shown());
        let shifted = Point {
            x: before.x - frame.x,
            y: before.y - frame.y,
        };
        let changes = self.glass.borrow_mut().change(&content, shape, shifted, still);
        self.shape.set(NSSize::new(shape.w, shape.h));
        let above = if self.part == Part::Board { ABOVE } else { EDGE };
        let needed = shape.needed(EDGE, above);
        let mut shown = needed;
        if self.glass.borrow().is_leaving() {
            // Room for what is still seen of the cards before.
            let old = self.part_shown.get();
            let old = Rect::new(old.x + shifted.x, old.y + shifted.y, old.w, old.h);
            shown = Rect::around([needed, old]).unwrap_or(needed);
        }
        self.show_part(shown, Point { x: frame.x, y: frame.y }, side);
        self.glass
            .borrow()
            .draw(if changes { 0.0 } else { f64::INFINITY }, shown);
        if !changes {
            self.cards.end();
            return;
        }
        let surface = Rc::downgrade(self);
        self.cards.begin(&self.panel, move |seconds| {
            let Some(surface) = surface.upgrade() else {
                return false;
            };
            if surface.glass.borrow().has_faded(seconds) {
                surface.tidy(needed);
            }
            let goes_on = surface.glass.borrow().draw(seconds, surface.part_shown.get());
            goes_on
        });
    }

    /// What was leaving is gone, and the window is only as large as it needs to be.
    fn tidy(&self, needed: Rect) {
        self.glass.borrow_mut().let_go();
        let page = self.frame();
        self.show_part(needed, Point { x: page.x, y: page.y }, self.side.get());
    }

    /// The window shows this part of the page, which lies there on the screen.
    fn show_part(&self, shown: Rect, page: Point, side: Corner) {
        self.part_shown.set(shown);
        let panel = Rect::new(page.x + shown.x, page.y + shown.y, shown.w, shown.h);
        let panel = turned_back(MainThreadMarker::from(&*self.panel), panel);
        if self.panel.frame() != panel {
            self.panel.setFrame_display(panel, true);
        }
        self.hang(side);
    }

    /// The page hangs its cards on this corner of the web view, which may be larger than they need.
    /// The window goes on showing the cards.
    pub fn hang(&self, side: Corner) {
        let (shape, room) = (self.shape.get(), self.room.get());
        let next = NSSize::new(room.width.max(shape.width), room.height.max(shape.height));
        self.room.set(next);
        let spare = NSSize::new(next.width - shape.width, next.height - shape.height);
        let (left, above) = (
            if side.right { spare.width } else { 0.0 },
            if side.bottom { spare.height } else { 0.0 },
        );
        let shown = self.part_shown.get();
        let at = NSPoint::new(-shown.x - left, shown.bottom() + above - next.height);
        self.web.setFrame(NSRect::new(at, next));
        // Then what it drew last is not where the cards are now.
        let turned = side != self.side.replace(side) && spare != NSSize::ZERO;
        let grown = (side.right && next.width != room.width) || (side.bottom && next.height != room.height);
        if self.is_shown() && (turned || grown) {
            self.look_away();
        }
    }

    /// What is in the page is somewhere else in it now, but it has not drawn that yet: for these two pictures only
    /// the glass is seen.
    fn look_away(&self) {
        let (paints, number) = (self.paints.0.clone(), self.paints.end());
        self.web.setAlphaValue(0.0);
        let web = self.web.clone();
        let drawn = RcBlock::new(move |_: *mut AnyObject, _: *mut NSError| {
            if paints.get() == number {
                web.setAlphaValue(1.0);
            }
        });
        // SAFETY: on the main thread; the script takes and gives nothing. It is answered in any case, also by a page
        // that is gone.
        unsafe {
            self.web
                .callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler(
                    ns_string!(
                        "await Promise.race([new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))), \
                         new Promise((late) => setTimeout(late, 200))])"
                    ),
                    None,
                    None,
                    &WKContentWorld::defaultClientWorld(MainThreadMarker::from(&*self.panel)),
                    Some(&drawn),
                );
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
        self.shown.set(true);
        self.panel.orderFrontRegardless();
        self.fade_to(1.0, if still { 0.0 } else { COMES });
    }

    pub fn hide(&self, at_once: bool) {
        self.shown.set(false);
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
        if self.glass.borrow().is_leaving() {
            self.glass.borrow_mut().let_go();
        }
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
        for movement in [&self.paints, &self.window, &self.cards, &self.fade] {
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
    web.setAutoresizingMask(NSAutoresizingMaskOptions::empty());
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

/// Calls `changed` when a screen comes, goes or changes, when the system gets dark or light, and when another desktop
/// comes, which may belong to a program that fills the screen.
pub fn watch(app: &AppHandle, changed: impl Fn() + Clone + Send + 'static) {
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
                &hears(Box::new(changed.clone())),
            ),
        );
        let app = app.clone();
        std::mem::forget(
            NSWorkspace::sharedWorkspace()
                .notificationCenter()
                .addObserverForName_object_queue_usingBlock(
                    Some(NSWorkspaceActiveSpaceDidChangeNotification),
                    None,
                    Some(&main),
                    &hears(Box::new(move || {
                        changed();
                        let changed = changed.clone();
                        super::after(&app, DESKTOP_IS_THERE, move |_| changed());
                    })),
                ),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ICONS: isize = -2_147_483_603;

    fn window(level: isize, x: f64, y: f64, w: f64, h: f64) -> Lies {
        Lies {
            level,
            at: Rect::new(x, y, w, h),
        }
    }

    #[test]
    fn a_program_that_fills_the_screen_is_seen_from_what_its_desktop_lacks() {
        let screen = Rect::new(0.0, 0.0, 2560.0, 1440.0);
        let (bar, icons) = (
            window(24, 0.0, 0.0, 2560.0, 30.0),
            window(ICONS, 0.0, 0.0, 2560.0, 1440.0),
        );
        let full = || window(0, 0.0, 0.0, 2560.0, 1440.0);
        // As macOS 27.3 has them: a window that fills the screen, and the same one on a desktop.
        assert!(fills(screen, ICONS, &[full(), window(0, 0.0, 0.0, 2560.0, 52.0)]));
        assert!(!fills(screen, ICONS, &[bar, full()]));
        assert!(!fills(screen, ICONS, &[full(), icons]));
        // Nothing there says nothing, and neither does a small window.
        assert!(!fills(screen, ICONS, &[]));
        assert!(!fills(screen, ICONS, &[window(0, 300.0, 200.0, 800.0, 600.0)]));
        // Two beside each other, under a notch.
        let halves = [
            window(0, 0.0, 38.0, 1275.0, 1402.0),
            window(0, 1285.0, 38.0, 1275.0, 1402.0),
        ];
        assert!(fills(screen, ICONS, &halves));
        // Only the other screen is filled.
        let other = window(0, 2560.0, 200.0, 1512.0, 982.0);
        assert!(!fills(screen, ICONS, &[window(24, 0.0, 0.0, 2560.0, 30.0), other]));
    }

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
