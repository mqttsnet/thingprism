//! The board and the glance on Windows and Linux: windows of Tauri without a frame, a place in the taskbar and the
//! keyboard. Neither system has glass that a window can put under a part of itself, so the page draws its cards
//! nearly solid. The window follows the pointer here and not by the system: Windows does not draw a window that
//! never comes to the front while it moves it.
//!
//! Compiled for both and not tried on either (see README).

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use std::sync::mpsc;
use std::time::{Duration, Instant};

use tauri::window::Monitor;
use tauri::{AppHandle, PhysicalPosition, PhysicalSize, WebviewWindow, WindowEvent};

#[cfg(windows)]
use super::geometry::screen_at;
use super::geometry::{Corner, Point, Rect, Screen};
use super::told::{Look, Shape};
use super::{Able, Part};

/// Nobody says when a screen comes or goes, or when a program fills one.
const LOOKS_AROUND: Duration = Duration::from_millis(1500);

/// The glance hears nothing of the pointer over it: it is looked for.
pub const HEARS_POINTER: bool = false;

#[cfg(windows)]
pub fn able(_app: &AppHandle) -> Able {
    Able {
        board: true,
        glance: true,
        click_through: true,
        ..Able::default()
    }
}

/// Wayland lets no program say where its window lies or that it stays above others. With X11 a clear window needs
/// a desktop that puts windows together; without one it would be black. The icon says nothing about the pointer.
#[cfg(target_os = "linux")]
pub fn able(_app: &AppHandle) -> Able {
    use gtk::gdk::prelude::*;

    let x11 = gtk::gdk::Display::default().is_some_and(|display| display.type_().name() == "GdkX11Display");
    let board = x11 && gtk::gdk::Screen::default().is_some_and(|screen| screen.is_composited());
    Able {
        board,
        click_through: board,
        ..Able::default()
    }
}

fn screen(monitor: &Monitor) -> Screen {
    let (at, size, work) = (monitor.position(), monitor.size(), monitor.work_area());
    let rect = |at: &PhysicalPosition<i32>, size: &PhysicalSize<u32>| {
        Rect::new(at.x.into(), at.y.into(), size.width.into(), size.height.into())
    };
    Screen {
        id: monitor.name().cloned().unwrap_or_default(),
        whole: rect(at, size),
        visible: rect(&work.position, &work.size),
        unit: monitor.scale_factor(),
    }
}

/// The first one is the main one.
pub fn screens(app: &AppHandle) -> Vec<Screen> {
    let first = app.primary_monitor().ok().flatten().map(|monitor| screen(&monitor));
    let mut all: Vec<Screen> = app
        .available_monitors()
        .unwrap_or_default()
        .iter()
        .map(screen)
        .collect();
    all.sort_by_key(|screen| Some(screen) != first.as_ref());
    all
}

pub fn pointer(app: &AppHandle) -> Point {
    let at = app.cursor_position().unwrap_or_default();
    Point { x: at.x, y: at.y }
}

pub fn icon_rect(_app: &AppHandle, rect: &tauri::Rect) -> Rect {
    let (at, size) = (rect.position.to_physical::<f64>(1.0), rect.size.to_physical::<f64>(1.0));
    Rect::new(at.x, at.y, size.width, size.height)
}

/// The left button is down, wherever the pointer is.
#[cfg(windows)]
pub fn holds(_app: &AppHandle) -> bool {
    use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON, VK_RBUTTON};
    use windows::Win32::UI::WindowsAndMessaging::{GetSystemMetrics, SM_SWAPBUTTON};

    // SAFETY: both only read. For who has exchanged the buttons the system tells the other one here.
    unsafe {
        let button = if GetSystemMetrics(SM_SWAPBUTTON) == 0 {
            VK_LBUTTON
        } else {
            VK_RBUTTON
        };
        GetAsyncKeyState(i32::from(button.0)) < 0
    }
}

#[cfg(target_os = "linux")]
pub fn holds(_app: &AppHandle) -> bool {
    use gtk::gdk::prelude::*;

    let pointer = gtk::gdk::Display::default()
        .and_then(|display| display.default_seat())
        .and_then(|seat| seat.pointer());
    let root = gtk::gdk::Screen::default().and_then(|screen| screen.root_window());
    let (Some(pointer), Some(root)) = (pointer, root) else {
        return false;
    };
    root.device_position(&pointer)
        .3
        .contains(gtk::gdk::ModifierType::BUTTON1_MASK)
}

/// The system was told to leave out what moves.
#[cfg(windows)]
pub fn prefers_stillness() -> bool {
    use windows::Win32::UI::WindowsAndMessaging::{
        SystemParametersInfoW, SPI_GETCLIENTAREAANIMATION, SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS,
    };

    let mut moves = windows::core::BOOL::from(true);
    // SAFETY: the system writes a BOOL into ours.
    let known = unsafe {
        SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION,
            0,
            Some((&raw mut moves).cast()),
            SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS(0),
        )
    };
    known.is_ok() && !moves.as_bool()
}

#[cfg(target_os = "linux")]
pub fn prefers_stillness() -> bool {
    use gtk::prelude::*;

    gtk::Settings::default().is_some_and(|settings| !settings.is_gtk_enable_animations())
}

/// A program fills the screen this lies on.
#[cfg(windows)]
pub fn is_covered(app: &AppHandle, at: Rect) -> bool {
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::{GetClassNameW, GetForegroundWindow, GetWindowRect};

    let mut rect = RECT::default();
    let mut class = [0u16; 32];
    // SAFETY: the window may be gone by now, then the calls fail; both buffers are ours.
    let length = unsafe {
        let front = GetForegroundWindow();
        if front.is_invalid() || GetWindowRect(front, &mut rect).is_err() {
            return false;
        }
        GetClassNameW(front, &mut class)
    };
    let class = String::from_utf16_lossy(&class[..usize::try_from(length).unwrap_or_default()]);
    // The desktop itself is as large as the screen.
    if ["Progman", "WorkerW"].contains(&class.as_str()) {
        return false;
    }
    let screens = screens(app);
    screen_at(&screens, at.centre()).is_some_and(|screen| fills(rect_of(rect), screen.whole))
}

#[cfg(windows)]
fn rect_of(rect: windows::Win32::Foundation::RECT) -> Rect {
    let (x, y) = (f64::from(rect.left), f64::from(rect.top));
    Rect::new(x, y, f64::from(rect.right) - x, f64::from(rect.bottom) - y)
}

#[cfg_attr(not(windows), allow(dead_code))]
fn fills(window: Rect, screen: Rect) -> bool {
    window.x <= screen.x
        && window.y <= screen.y
        && window.right() >= screen.right()
        && window.bottom() >= screen.bottom()
}

/// With X11 a window that fills the screen is above those that stay above others, whatever we want.
#[cfg(target_os = "linux")]
pub fn is_covered(_app: &AppHandle, _at: Rect) -> bool {
    false
}

/// What a window tells about.
pub enum Heard {
    #[expect(dead_code, reason = "only macOS says it, see HEARS_POINTER")]
    Over(bool),
    /// The keyboard went to somebody else.
    Left,
}

type Draws = Box<dyn FnMut(f64) -> bool>;

pub struct Surface {
    window: WebviewWindow,
    part: Part,
    shown: Cell<bool>,
    /// Where the pointer has hold of the window, from its upper left corner.
    grip: Cell<Point>,
    moves: Rc<Cell<u64>>,
    draws: Rc<RefCell<Option<Draws>>>,
}

impl Surface {
    pub fn new(window: WebviewWindow, part: Part, hears: impl Fn(Heard) + Send + 'static) -> Result<Self, String> {
        #[cfg(windows)]
        leave_the_switcher(&window)?;
        window.on_window_event(move |event| {
            if let WindowEvent::Focused(false) = event {
                hears(Heard::Left);
            }
        });
        Ok(Self {
            window,
            part,
            shown: Cell::new(false),
            grip: Cell::default(),
            moves: Rc::default(),
            draws: Rc::default(),
        })
    }

    pub fn page(&self) -> &WebviewWindow {
        &self.window
    }

    pub fn is_shown(&self) -> bool {
        self.shown.get()
    }

    /// The window, from the upper left corner of the first screen.
    pub fn frame(&self) -> Rect {
        let at = self.window.outer_position().unwrap_or_default();
        let size = self.window.inner_size().unwrap_or_default();
        Rect::new(at.x.into(), at.y.into(), size.width.into(), size.height.into())
    }

    pub fn look(&self, look: &Look) {
        let board = self.part == Part::Board;
        let _ = self.window.set_always_on_top(!board || look.top);
        let _ = self.window.set_ignore_cursor_events(board && look.click_through);
    }

    /// The page is as large as the window here, so it does not matter on which corner it hangs.
    pub fn hang(&self, _side: Corner) {}

    pub fn lay(&self, _shape: &Shape, frame: Rect, _side: Corner, _still: bool) {
        self.moves.set(self.moves.get() + 1);
        if self.frame() != frame {
            let _ = self
                .window
                .set_size(PhysicalSize::new(frame.w.round(), frame.h.round()));
            self.move_to(Point { x: frame.x, y: frame.y });
        }
    }

    pub fn move_to(&self, at: Point) {
        let _ = self
            .window
            .set_position(PhysicalPosition::new(at.x.round(), at.y.round()));
    }

    pub fn show(&self, _still: bool) {
        self.shown.set(self.window.show().is_ok());
    }

    pub fn hide(&self, _at_once: bool) {
        self.shown.set(false);
        let _ = self.window.hide();
    }

    /// The glance has the keyboard while it is kept open.
    pub fn keys(&self, takes: bool) {
        if self.window.is_focused().unwrap_or(false) != takes {
            let _ = self.window.set_focusable(takes);
            if takes {
                let _ = self.window.set_focus();
            }
        }
    }

    /// The pointer has hold of the window here.
    pub fn drag(&self, pointer: Point) {
        let frame = self.frame();
        self.grip.set(Point {
            x: pointer.x - frame.x,
            y: pointer.y - frame.y,
        });
    }

    /// Where the window is with the pointer there.
    pub fn follow(&self, pointer: Point) -> Rect {
        let grip = self.grip.get();
        let at = Point {
            x: pointer.x - grip.x,
            y: pointer.y - grip.y,
        };
        self.move_to(at);
        let frame = self.frame();
        Rect::new(at.x, at.y, frame.w, frame.h)
    }

    /// The page hears of that by itself: the pointer never leaves the window.
    pub fn release(&self) {}

    /// Calls `draws` with the seconds since now for every picture, until it says false or something else moves
    /// the window.
    pub fn animate(&self, draws: impl FnMut(f64) -> bool + 'static) {
        let number = self.moves.get() + 1;
        self.moves.set(number);
        *self.draws.borrow_mut() = Some(Box::new(draws));
        let (window, part) = (self.window.clone(), self.part);
        std::thread::spawn(move || {
            let begun = Instant::now();
            loop {
                wait_for_picture();
                let (tell, hear) = mpsc::channel();
                let asked = window.run_on_main_thread(move || {
                    let goes_on = super::surface(part).is_some_and(|surface| surface.draw(number, begun));
                    let _ = tell.send(goes_on);
                });
                // One picture after the other: a busy app gets fewer of them and not all of them later.
                if asked.is_err() || !hear.recv().unwrap_or(false) {
                    return;
                }
            }
        });
    }

    fn draw(&self, number: u64, begun: Instant) -> bool {
        if self.moves.get() != number {
            return false;
        }
        // Taken out while it draws: what it does may begin another movement.
        let Some(mut draws) = self.draws.borrow_mut().take() else {
            return false;
        };
        let goes_on = draws(begun.elapsed().as_secs_f64());
        if goes_on && self.moves.get() == number {
            *self.draws.borrow_mut() = Some(draws);
        }
        goes_on
    }
}

impl Drop for Surface {
    fn drop(&mut self) {
        self.moves.set(self.moves.get() + 1);
        let _ = self.window.destroy();
    }
}

/// Without this it would be among the windows Alt+Tab goes through. Windows shows such a window on every desktop.
#[cfg(windows)]
fn leave_the_switcher(window: &WebviewWindow) -> Result<(), String> {
    use windows::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, SetWindowLongPtrW, GWL_EXSTYLE, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW,
    };

    let handle = window.hwnd().map_err(|error| error.to_string())?;
    // SAFETY: the window is alive as long as `window` is, and this is the thread it was made on.
    unsafe {
        let style = GetWindowLongPtrW(handle, GWL_EXSTYLE);
        let style = (style & !(WS_EX_APPWINDOW.0 as isize)) | WS_EX_TOOLWINDOW.0 as isize;
        SetWindowLongPtrW(handle, GWL_EXSTYLE, style);
    }
    Ok(())
}

/// Until the screen shows the next picture.
#[cfg(windows)]
fn wait_for_picture() {
    // SAFETY: it only waits. It fails when nothing puts the windows together, as in some remote sessions.
    if unsafe { windows::Win32::Graphics::Dwm::DwmFlush() }.is_err() {
        std::thread::sleep(Duration::from_millis(8));
    }
}

#[cfg(target_os = "linux")]
fn wait_for_picture() {
    std::thread::sleep(Duration::from_millis(8));
}

/// Calls `changed` when a screen comes, goes or changes, and when a program begins or ends to fill one.
pub fn watch(app: &AppHandle, changed: impl Fn() + Clone + Send + 'static) {
    let app = app.clone();
    std::thread::spawn(move || {
        let mut before = None;
        loop {
            std::thread::sleep(LOOKS_AROUND);
            let (tell, hear) = mpsc::channel();
            let own = app.clone();
            let asked = app.run_on_main_thread(move || {
                let screens = screens(&own);
                let covered: Vec<bool> = screens.iter().map(|screen| is_covered(&own, screen.whole)).collect();
                let _ = tell.send((screens, covered));
            });
            let (Ok(()), Ok(now)) = (asked, hear.recv()) else {
                return;
            };
            if before.as_ref().is_some_and(|before| *before != now) {
                let _ = app.run_on_main_thread(changed.clone());
            }
            before = Some(now);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_large_window_is_not_a_full_one() {
        let screen = Rect::new(-1920.0, 0.0, 1920.0, 1080.0);
        assert!(fills(screen, screen));
        // Maximised: a little over the edges, but not over the taskbar.
        assert!(!fills(Rect::new(-1928.0, -8.0, 1936.0, 1048.0), screen));
        assert!(!fills(Rect::new(0.0, 0.0, 1920.0, 1080.0), screen));
    }
}
