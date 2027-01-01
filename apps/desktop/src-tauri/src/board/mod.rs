//! 悬浮看板, the board on the desktop, and the glance under the icon in the menu bar.
//!
//! The shell knows nothing about accounts. The page in the main window lives on while that is hidden; it works out
//! what is shown and hands it over (`board_fill`), and the shell passes it on to a small page of our server,
//! `/board.html`, that draws it: once for the board, once for the glance. That page is as untrusted as any other:
//! it may call the four commands at the end of this file, cannot go anywhere else, and has none of the cookies.
//!
//! - `told`: what the pages may say, and how much
//! - `geometry`: screens, edges and corners; `glide`: how a thrown board comes to rest; `hover`: when the glance
//!   comes and goes. No window in any of them.
//! - `macos` with `glass`, `plain`: the windows themselves; `plain` is Windows and Linux
//! - `beside`: what stands by the icon; `widgets`: the file for the system's widgets (macOS)
//!
//! Everything about it happens on the main thread, where its state is.

mod beside;
mod geometry;
#[cfg(target_os = "macos")]
mod glass;
mod glide;
mod hover;
#[cfg_attr(target_os = "macos", path = "macos.rs")]
#[cfg_attr(not(target_os = "macos"), path = "plain.rs")]
mod system;
mod told;
#[cfg(target_os = "macos")]
mod widgets;

use std::cell::RefCell;
use std::rc::Rc;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::Value;
use tauri::tray::{MouseButton, MouseButtonState, TrayIconEvent};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

use crate::{lock, server, settings, window};
use geometry::{by_the_icon, landing, screen_at, Corner, Place, Point, Rect, Screen};
use glide::{further, Glide, Track};
use hover::{Hover, Sign, Wait};
use system::{Heard, Surface};
use told::{deed, Card, Deed, Filled, PageState, Shape};

pub use geometry::Places;

/// The page of both windows, on our server.
const PAGE: &str = "/board.html";
/// What is not shown is given back after this time, with the memory it takes.
const UNUSED: [Duration; 2] = [Duration::from_secs(60), Duration::from_secs(5 * 60)];
/// However it was thrown.
const RESTS_WITHIN: Duration = Duration::from_secs(2);
/// How much shows through the glance.
const GLANCE_CLEAR: f64 = 32.0;
/// The main page is loaded again: so long it has to say what is on the board.
const PAGE_IS_BACK: Duration = Duration::from_secs(10);
const NOBODY_AFTER: Duration = Duration::from_secs(60);
/// A click on the icon takes the keyboard from the glance first: what was open a moment ago is not opened again.
const SAME_CLICK: Duration = Duration::from_millis(400);

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Part {
    Board,
    Glance,
}

impl Part {
    const ALL: [Self; 2] = [Self::Board, Self::Glance];

    /// The name of its window, and what its page is asked for.
    const fn name(self) -> &'static str {
        match self {
            Self::Board => "board",
            Self::Glance => "glance",
        }
    }

    /// Of a window that asks for something, as long as its own page is in it.
    fn of(window: &WebviewWindow) -> Option<Self> {
        let own = window.url().is_ok_and(|url| url.path() == PAGE);
        Self::ALL.into_iter().find(|part| own && part.name() == window.label())
    }
}

/// The windows here, which are not to be hidden and shown as others are.
pub const WINDOWS: [&str; 2] = [Part::Board.name(), Part::Glance.name()];

/// What this system can do; the settings leave out the rest.
#[derive(Clone, Copy, Debug, Default, Serialize)]
pub struct Able {
    pub board: bool,
    pub glance: bool,
    pub glass: bool,
    pub widgets: bool,
    pub click_through: bool,
    /// The percent or a ring by the icon.
    pub beside: bool,
}

/// A window of the two, once it is there.
#[derive(Default)]
struct Slot {
    surface: Option<Rc<Surface>>,
    /// What its page said last.
    shape: Option<Shape>,
    /// It is being made.
    comes: bool,
    /// Counts showing and hiding, so that it is only given back when it was not used since.
    used: u64,
}

#[derive(Default)]
struct State {
    filled: Filled,
    /// Counts what the main page has brought.
    fills: u64,
    /// Nobody is signed in. Not the same as a page that has not said anything yet.
    nobody: bool,
    /// It was closed on the board itself; that counts until the main page brings the next.
    off: bool,
    held: bool,
    glides: bool,
    /// Counts how often it was let go.
    throws: u64,
    screens: Vec<Screen>,
    slots: [Slot; 2],
    hover: Hover,
    icon: Rect,
    /// When the glance went because the keyboard went to somebody else.
    left: Option<Instant>,
    /// Chosen in a link before there was a page to do it.
    waiting: Option<String>,
}

thread_local! {
    static STATE: RefCell<State> = RefCell::default();
}

/// Only for a moment: nothing that may call back is done inside.
fn with<T>(work: impl FnOnce(&mut State) -> T) -> T {
    STATE.with_borrow_mut(work)
}

fn surface(part: Part) -> Option<Rc<Surface>> {
    with(|state| state.slots[part as usize].surface.clone())
}

pub fn setup(app: &AppHandle) {
    if system::able(app).board {
        let own = app.clone();
        system::watch(app, move || {
            let screens = system::screens(&own);
            with(|state| {
                if state.screens != screens {
                    // Whatever moved, moved on a screen that is no longer like that.
                    (state.held, state.glides, state.screens) = (false, false, screens);
                }
            });
            again(&own);
        });
    }
}

/// Runs later on the main thread.
fn after(app: &AppHandle, time: Duration, work: impl FnOnce(&AppHandle) + Send + 'static) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        tokio::time::sleep(time).await;
        let own = app.clone();
        let _ = app.run_on_main_thread(move || work(&own));
    });
}

/// Something is to be shown, and nobody has to be kept from seeing it.
fn may_show(app: &AppHandle) -> bool {
    !lock::is_locked(app) && with(|state| state.filled.content.is_some())
}

/// A click on the icon shows the glance, so it does nothing else.
pub fn has_glance(app: &AppHandle) -> bool {
    system::able(app).glance && may_show(app)
}

/// Makes everything as it is to be now: after new facts, a lock, or another screen.
pub fn again(app: &AppHandle) {
    let (may, able) = (may_show(app), system::able(app));
    let board = may && able.board && wants_board(app);
    if board {
        appear(app, Part::Board);
    } else {
        vanish(app, Part::Board);
    }
    if !may && with(|state| state.hover.shown) {
        with(|state| state.hover.sees(Sign::Gone));
    }
    follow(app);
    let glance = with(|state| state.filled.glance.clone());
    beside::show(app, may.then_some(&glance), may && able.glance);
    #[cfg(target_os = "macos")]
    {
        let (content, nobody) = with(|state| (state.filled.content.clone(), state.nobody));
        if content.is_some() || nobody {
            widgets::keep(app, content, lock::is_locked(app));
        }
    }
}

/// The board is on, and no program that fills the screen is to have it to itself.
fn wants_board(app: &AppHandle) -> bool {
    let (on, gives_way) = with(|state| {
        let look = &state.filled.look;
        (look.on && !state.off, look.hide_in_full_screen)
    });
    let covered = || {
        let screens = system::screens(app);
        let place = place(&screens, &settings::get(app).board_places).and_then(|place| place.on(&screens, 1.0, 1.0));
        place.is_some_and(|at| system::is_covered(app, at))
    };
    on && !(gives_way && covered())
}

/// Shows a window, or makes it first, and tells its page what is new.
fn appear(app: &AppHandle, part: Part) {
    let Some(surface) = surface(part) else {
        make(app, part);
        return;
    };
    with(|state| state.slots[part as usize].used += 1);
    let mut look = with(|state| state.filled.look.clone());
    if part == Part::Glance {
        // How clear the board is, is a matter of taste; the glance is there to be read, over whatever is open.
        look.clear = GLANCE_CLEAR;
    }
    surface.look(&look);
    tell(app, part);
    arrange(app, part);
}

fn vanish(app: &AppHandle, part: Part) {
    let Some(surface) = surface(part) else { return };
    if surface.is_shown() {
        // What others are not to see goes at once.
        surface.hide(lock::is_locked(app) || is_still());
        let used = with(|state| {
            let slot = &mut state.slots[part as usize];
            slot.used += 1;
            slot.used
        });
        give_back_when_unused(app, part, used);
    }
}

fn give_back_when_unused(app: &AppHandle, part: Part, used: u64) {
    after(app, UNUSED[part as usize], move |_| {
        let unused = with(|state| {
            let slot = &mut state.slots[part as usize];
            let unused = slot.used == used && slot.surface.as_ref().is_some_and(|surface| !surface.is_shown());
            unused.then(|| std::mem::take(slot))
        });
        drop(unused);
    });
}

fn make(app: &AppHandle, part: Part) {
    let Some(address) = server::address(app) else { return };
    let begins = with(|state| !std::mem::replace(&mut state.slots[part as usize].comes, true));
    if !begins {
        return;
    }
    let app = app.clone();
    // Not here: on Windows a window cannot be made while the main thread is busy with a command.
    std::thread::spawn(move || {
        let made = build(&app, &address, part);
        let own = app.clone();
        let _ = app.run_on_main_thread(move || {
            let made = made.map_err(|error| error.to_string()).and_then(|window| {
                let hears = own.clone();
                Surface::new(window, part, move |heard| hear(&hears, part, heard))
            });
            let used = with(|state| {
                let slot = &mut state.slots[part as usize];
                slot.comes = false;
                slot.used
            });
            match made {
                Ok(surface) => {
                    with(|state| state.slots[part as usize].surface = Some(Rc::new(surface)));
                    give_back_when_unused(&own, part, used);
                    again(&own);
                }
                Err(error) => eprintln!("the {} could not be made: {error}", part.name()),
            }
        });
    });
}

fn build(app: &AppHandle, address: &str, part: Part) -> tauri::Result<WebviewWindow> {
    let url = Url::parse(&format!("{address}{PAGE}?part={}", part.name())).expect("an address of ours");
    let own = url.clone();
    let mut window = WebviewWindowBuilder::new(app, part.name(), WebviewUrl::External(url))
        .title("ThingPrism")
        .visible(false)
        .focused(false)
        .focusable(false)
        .decorations(false)
        // Nobody can take hold of its edges, but GTK gives a window that is not resizable no other size.
        .resizable(cfg!(target_os = "linux"))
        .shadow(false)
        .skip_taskbar(true)
        .transparent(true)
        .accept_first_mouse(true)
        // It has everything it shows from us: no cookie, and nothing the main page has stored.
        .incognito(true)
        .disable_drag_drop_handler()
        .on_navigation(move |url| url.origin() == own.origin() && url.path() == PAGE)
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .on_download(|_, _| false);
    if part == Part::Board {
        window = window.inner_size(320.0, 320.0);
    }
    window.build()
}

/// What the page of a window gets, now.
fn for_page(app: &AppHandle, part: Part) -> Value {
    let glass = system::able(app).glass;
    with(|state| {
        let place = place(&system::screens(app), &settings::get(app).board_places);
        state.filled.for_page(PageState {
            glass,
            pinned: part == Part::Glance && state.hover.pinned,
            held: part == Part::Board && state.held,
            right: place.as_ref().is_none_or(|place| place.right),
            bottom: part == Part::Board && place.as_ref().is_some_and(|place| place.bottom),
        })
    })
}

fn tell(app: &AppHandle, part: Part) {
    if let Some(surface) = surface(part) {
        window::tell(surface.page(), "board", &for_page(app, part));
    }
}

/// Where the board lies with these screens.
fn place(screens: &[Screen], places: &Places) -> Option<Place> {
    places
        .get(screens)
        .cloned()
        // Notifications come to the upper right corner on macOS, to the lower right one on Windows.
        .or_else(|| screens.first().map(|screen| Place::first(screen, !cfg!(windows))))
}

/// The window around what is seen of it.
fn window_around(shape: &Shape, body: Rect, unit: f64) -> Rect {
    let seen = shape.body();
    Rect::new(
        body.x - seen.x * unit,
        body.y - seen.y * unit,
        shape.w * unit,
        shape.h * unit,
    )
}

/// Puts a window where it belongs, as large as its page says. Nothing before the page has said that.
fn arrange(app: &AppHandle, part: Part) {
    let (Some(surface), Some(shape)) = (surface(part), with(|state| state.slots[part as usize].shape.clone())) else {
        return;
    };
    let screens = system::screens(app);
    let seen = shape.body();
    let (body, side) = match part {
        // Its corner may be somewhere else until it rests; then this is called again.
        Part::Board if with(|state| state.held || state.glides) => return,
        Part::Board => {
            let Some(place) = place(&screens, &settings::get(app).board_places) else {
                return;
            };
            (place.on(&screens, seen.w, seen.h), place.corner())
        }
        Part::Glance => {
            let body = by_the_icon(&screens, with(|state| state.icon), seen.w, seen.h);
            (body, Corner::default())
        }
    };
    let Some(body) = body else { return };
    let unit = screen_at(&screens, body.centre()).map_or(1.0, |screen| screen.unit);
    surface.lay(&shape, window_around(&shape, body, unit), side, is_still());
    let shown = match part {
        Part::Board => wants_board(app),
        Part::Glance => with(|state| state.hover.shown),
    };
    if shown && may_show(app) && !surface.is_shown() {
        surface.show(is_still());
    }
}

/// Less motion: chosen in our settings or in the system's.
fn is_still() -> bool {
    with(|state| state.filled.look.still) || system::prefers_stillness()
}

/// The board was let go with this speed: it goes on and comes to rest inside of what is seen of a screen.
/// `frame`: where its window was then.
fn let_go(app: &AppHandle, frame: Rect, speed: Point) {
    let (Some(surface), Some(shape)) = (
        surface(Part::Board),
        with(|state| state.slots[Part::Board as usize].shape.clone()),
    ) else {
        return;
    };
    let screens = system::screens(app);
    let unit = screen_at(&screens, frame.centre()).map_or(1.0, |screen| screen.unit);
    let seen = shape.body();
    let body = Rect::new(
        frame.x + seen.x * unit,
        frame.y + seen.y * unit,
        seen.w * unit,
        seen.h * unit,
    );
    let Some((screen, to)) = landing(&screens, body, further(speed)) else {
        return;
    };
    let rests = Rect::new(to.x, to.y, seen.w * screen.unit, seen.h * screen.unit);
    let place = Place::of(screen, rests);
    let side = place.corner();
    let kept = settings::change(app, |settings| settings.board_places.keep(&screens, place));
    if let Err(error) = kept {
        eprintln!("the place of the board is not kept: {error}");
    }
    let number = with(|state| {
        (state.held, state.glides) = (false, true);
        state.throws += 1;
        state.throws
    });
    surface.release();
    tell(app, Part::Board);
    surface.hang(side);
    let rested = move |app: &AppHandle| {
        if with(|state| state.throws == number && std::mem::take(&mut state.glides)) {
            arrange(app, Part::Board);
        }
    };
    if is_still() {
        rested(app);
        return;
    }
    // A screen that is asleep shows no pictures, and the board would never come to rest.
    after(app, RESTS_WITHIN, rested);
    let from = Point { x: frame.x, y: frame.y };
    let to = window_around(&shape, rests, screen.unit);
    let glide = Glide::new(from, Point { x: to.x, y: to.y }, speed);
    let (moves, app) = (surface.clone(), app.clone());
    surface.animate(move |seconds| {
        let (at, rests) = glide.at(seconds);
        moves.move_to(at);
        if rests {
            rested(&app);
        }
        !rests
    });
}

/// What a window hears that its page does not.
fn hear(app: &AppHandle, part: Part, heard: Heard) {
    match (part, heard) {
        (Part::Glance, Heard::Over(true)) => sign(app, Sign::OnGlance),
        (Part::Glance, Heard::Over(false)) => sign(app, Sign::OffGlance),
        (Part::Glance, Heard::Left) => {
            if with(|state| {
                state.left = Some(Instant::now());
                state.hover.shown
            }) {
                sign(app, Sign::Gone);
            }
        }
        (Part::Board, _) => {}
    }
}

/// Something happened to the icon.
pub fn icon(app: &AppHandle, event: &TrayIconEvent) {
    let able = has_glance(app);
    let lies = |rect: &tauri::Rect| {
        let rect = system::icon_rect(app, rect);
        with(|state| state.icon = rect);
    };
    match event {
        TrayIconEvent::Enter { rect, .. } if able => {
            lies(rect);
            let calls = with(|state| state.filled.glance.hover);
            sign(app, Sign::OnIcon { calls });
        }
        TrayIconEvent::Leave { .. } => sign(app, Sign::OffIcon),
        TrayIconEvent::Click {
            button: MouseButton::Left,
            button_state: MouseButtonState::Up,
            rect,
            ..
        } if able => {
            lies(rect);
            let closed_by_it = with(|state| state.left.take()).is_some_and(|left| left.elapsed() < SAME_CLICK);
            sign(app, if closed_by_it { Sign::Gone } else { Sign::Clicked });
        }
        TrayIconEvent::Click {
            button: MouseButton::Right,
            ..
        } => sign(app, Sign::Gone),
        _ => {}
    }
}

fn sign(app: &AppHandle, sign: Sign) {
    if let Some(wait) = with(|state| state.hover.sees(sign)) {
        when_due(app, wait);
    }
    follow(app);
}

fn when_due(app: &AppHandle, wait: Wait) {
    after(app, wait.time, move |app| {
        let (icon, pointer) = (with(|state| state.icon), system::pointer(app));
        let glance = surface(Part::Glance).filter(|glance| glance.is_shown());
        let over = icon.holds(pointer) || glance.is_some_and(|glance| glance.frame().holds(pointer));
        with(|state| state.hover.due(wait.number, over));
        follow(app);
        // Where nobody says that the pointer leaves the glance, it is looked for again.
        if !system::HEARS_POINTER && over && with(|state| state.hover.shown) {
            sign(app, Sign::OffGlance);
        }
    });
}

/// Shows the glance or lets it go, as `hover` has it.
fn follow(app: &AppHandle) {
    let (shown, pinned) = with(|state| (state.hover.shown, state.hover.pinned));
    if shown {
        appear(app, Part::Glance);
    } else {
        vanish(app, Part::Glance);
    }
    if let Some(glance) = surface(Part::Glance) {
        glance.keys(shown && pinned && glance.is_shown());
    }
    beside::mark(app, shown);
}

/// The main page is loaded, for the first time, again or after it has died. It says soon what is to be shown. When
/// it does not, nothing is; and when it still says nothing after a minute it is the one that asks for the sign-in:
/// then the widgets show nothing of the last person either.
pub fn page_left(app: &AppHandle) {
    if !window::has_page(app) {
        return; // what the window shows while the server starts
    }
    let fills = with(|state| state.fills);
    after(app, PAGE_IS_BACK, move |app| {
        if with(|state| state.fills == fills && state.filled.content.take().is_some()) {
            again(app);
        }
    });
    after(app, NOBODY_AFTER, move |app| {
        if with(|state| state.fills == fills && !std::mem::replace(&mut state.nobody, true)) {
            again(app);
        }
    });
}

/// Lets the main page do something it knows: `page:<name>` or `account:<id>`, from a link. Whether it was
/// something of that kind.
pub fn ask_page(app: &AppHandle, what: String) -> bool {
    if deed(&what) != Some(Deed::InWindow) {
        return false;
    }
    if with(|state| state.fills > 0) {
        window::tell_page(app, "board", &serde_json::json!({ "what": what }));
    } else {
        // The app was started by it: when the page fills the board for the first time it listens too.
        with(|state| state.waiting = Some(what));
    }
    true
}

#[tauri::command]
pub fn board_state(app: AppHandle) -> Able {
    system::able(&app)
}

/// The main page says what is on the board, how it looks, and what is by the icon.
#[tauri::command]
pub fn board_fill(app: AppHandle, content: String, look: Value, glance: Value) -> Result<(), String> {
    let filled = Filled::new(&content, look, glance)?;
    let waiting = with(|state| {
        state.filled = filled;
        state.fills += 1;
        (state.off, state.nobody) = (false, state.filled.content.is_none());
        state.waiting.take()
    });
    again(&app);
    if let Some(what) = waiting {
        ask_page(&app, what);
    }
    Ok(())
}

/// The page of a window is there and asks what to show.
#[tauri::command]
pub fn board_ready(app: AppHandle, window: WebviewWindow) -> Result<Value, String> {
    let part = Part::of(&window).ok_or("only the board asks this")?;
    Ok(for_page(&app, part))
}

/// The page of a window says how large it is and where its cards are.
#[tauri::command]
pub fn board_shape(
    app: AppHandle,
    window: WebviewWindow,
    width: f64,
    height: f64,
    cards: Vec<Card>,
) -> Result<(), String> {
    let part = Part::of(&window).ok_or("only the board says this")?;
    let shape = Shape::new(width, height, cards)?;
    with(|state| state.slots[part as usize].shape = Some(shape));
    arrange(&app, part);
    Ok(())
}

/// The pointer has taken hold of the board and moves: from here on the system moves the window with it.
#[tauri::command]
pub fn board_drag(app: AppHandle, window: WebviewWindow) {
    let (Some(Part::Board), Some(board)) = (Part::of(&window), surface(Part::Board)) else {
        return;
    };
    if !system::holds(&app) || with(|state| std::mem::replace(&mut state.held, true)) {
        return;
    }
    with(|state| state.glides = false);
    tell(&app, Part::Board);
    board.drag(system::pointer(&app));
    let (mut track, held) = (Track::default(), board.clone());
    board.animate(move |seconds| {
        let (pointer, holds) = (system::pointer(&app), system::holds(&app));
        track.add(seconds, pointer);
        let frame = held.follow(pointer);
        if !holds {
            let_go(&app, frame, track.speed());
        }
        holds
    });
}

/// Whether the pointer is over the cards, or over the buttons above them. The page asks when it hears that the pointer
/// has left: while its window changes its size it hears that also of a pointer that stays.
#[tauri::command]
pub fn board_over(app: AppHandle, window: WebviewWindow) -> bool {
    let Some(part) = Part::of(&window) else { return false };
    let (Some(surface), Some(shape)) = (surface(part), with(|state| state.slots[part as usize].shape.clone())) else {
        return false;
    };
    let (frame, body) = (surface.frame(), shape.body());
    let unit = frame.w / shape.w;
    Rect::new(frame.x + body.x * unit, frame.y, body.w * unit, body.bottom() * unit).holds(system::pointer(&app))
}

/// Something was clicked on the board or the glance.
#[tauri::command]
pub fn board_do(app: AppHandle, window: WebviewWindow, what: String) -> Result<(), String> {
    let part = Part::of(&window).ok_or("only the board asks this")?;
    let deed = deed(&what).ok_or("the board cannot do that")?;
    if !may_show(&app) {
        return Ok(());
    }
    if part == Part::Glance {
        sign(&app, Sign::Gone);
    }
    match deed {
        Deed::InWindow => window::show(&app),
        Deed::Quietly => {}
        Deed::Off => {
            with(|state| state.off = true);
            again(&app);
        }
    }
    window::tell_page(&app, "board", &serde_json::json!({ "what": what }));
    Ok(())
}
