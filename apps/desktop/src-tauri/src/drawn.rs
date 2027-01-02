//! macOS: a page that is not drawn any more comes back by itself.
//!
//! WebKit draws in a process of its own, one for all pages of an app. When that one hangs, as on a very busy Mac,
//! WebKit gives it up after 15 seconds. As long as the hung process has not really ended, the pages that were open
//! stay as they are, or empty, although they work, answer clicks and even get their animation frames. Loading such a
//! page again does not help, nor does hiding or resizing it: what is broken is the connection of the page's own
//! process, and only another process helps. (Measured on macOS 27.3 by stopping the drawing process. One that crashes
//! is replaced by WebKit itself.)
//!
//! So whenever a drawing process has ended, every page is asked, as soon as somebody can see it, to draw a dot where
//! nobody sees it and to read it back. It does so in a world of its own, which the page cannot see, and after a few
//! animation frames: a page that is hidden or hangs gets none, and then nothing is known about it.
//!
//! It is not asked at other times. Reading back waits for the drawing process, and one that is only slow would be
//! taken for hung because of our question, after the page has stood still for 15 seconds.

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::time::{Duration, Instant};

use block2::RcBlock;
use objc2::rc::{Retained, Weak};
use objc2::runtime::{AnyObject, NSObjectProtocol};
use objc2::{msg_send, sel, MainThreadMarker};
use objc2_app_kit::{NSWindow, NSWindowOcclusionState};
use objc2_foundation::{NSError, NSNumber, NSString};
use objc2_web_kit::{WKContentWorld, WKWebView};
use tauri::{AppHandle, Manager};

use crate::{views, window};

/// Draws the dot and answers whether it is there, or nothing when no frames come.
const DOT: &str = "
    const frame = () => new Promise((then) => requestAnimationFrame(then));
    const drawing = (async () => { for (let i = 0; i < 3; i += 1) await frame(); return true })();
    const waited = new Promise((then) => setTimeout(then, 1500, false));
    if (!(await Promise.race([drawing, waited]))) return null;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const pen = canvas.getContext('2d');
    if (!pen) return null;
    pen.fillRect(0, 0, 1, 1);
    return pen.getImageData(0, 0, 1, 1).data[3] > 0;
";

const EVERY: Duration = Duration::from_secs(2);
/// So many dots in a row have to be missing.
const ENOUGH: u8 = 3;
/// A page that is not drawn in its new process either is not loaded without end.
const TOO_SOON: Duration = Duration::from_secs(60);
/// An answer that does not come is not waited for any longer.
const LOST: Duration = Duration::from_secs(60);

/// What is known about one page.
struct Watch {
    /// A drawing process has ended since it was last seen drawn. A new page was never seen.
    doubt: bool,
    /// Since when its answer is waited for.
    asked: Option<Instant>,
    missing: u8,
    renewed: Option<Instant>,
}

impl Watch {
    const NEW: Self = Self {
        doubt: true,
        asked: None,
        missing: 0,
        renewed: None,
    };

    /// Whether to ask it now.
    fn asks(&mut self, now: Instant) -> bool {
        let waits = self.asked.is_some_and(|at| now.duration_since(at) < LOST);
        let due = self.doubt && !waits;
        if due {
            self.asked = Some(now);
        }
        due
    }

    /// `drawn`: none when nothing is known. Answers whether the page needs another process.
    fn hears(&mut self, drawn: Option<bool>, now: Instant) -> bool {
        self.asked = None;
        self.doubt = drawn != Some(true);
        self.missing = match drawn {
            Some(false) => self.missing.saturating_add(1),
            _ => 0,
        };
        let due = self.missing >= ENOUGH && self.renewed.is_none_or(|at| now.duration_since(at) >= TOO_SOON);
        if due {
            (self.missing, self.renewed) = (0, Some(now));
        }
        due
    }
}

thread_local! {
    static WATCHED: RefCell<HashMap<String, Watch>> = RefCell::new(HashMap::new());
    /// The process that drew when it was last looked at; 0 while there is none.
    static DRAWS: Cell<i32> = const { Cell::new(0) };
}

pub fn watch(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        loop {
            tokio::time::sleep(EVERY).await;
            let here = app.clone();
            if app.run_on_main_thread(move || look(&here)).is_err() {
                return; // the app ends
            }
        }
    });
}

fn look(app: &AppHandle) {
    let pages = views::native();
    let windows = app.webview_windows();
    WATCHED.with_borrow_mut(|watched| {
        watched.retain(|id, _| windows.contains_key(id) || pages.iter().any(|(page, _)| page == id));
    });
    for (label, own) in windows {
        // The splash is left out: what comes after it has another process anyway, and it would forget what it says.
        if label == window::MAIN && !window::has_page(app) {
            continue;
        }
        let asked = own.with_webview(move |web| {
            // SAFETY: Tauri gives the view of this window, alive for this call.
            let web: Option<Retained<WKWebView>> = unsafe { Retained::retain(web.inner().cast()) };
            if let Some(web) = web {
                if label == window::MAIN {
                    notice(&web);
                }
                ask(&label, &web);
            }
        });
        if let Err(error) = asked {
            eprintln!("cannot see whether a window is drawn: {error}");
        }
    }
    for (id, web) in pages {
        ask(&id, &web);
    }
}

/// Whether the drawing process, which is the same for all pages, is another one than before. WebKit tells its number
/// only in private; where it does not, each page is asked once, when it is new.
fn notice(web: &WKWebView) {
    if !web.respondsToSelector(sel!(_gpuProcessIdentifier)) {
        return;
    }
    // SAFETY: on the main thread; it takes nothing and gives a `pid_t`.
    let now: i32 = unsafe { msg_send![web, _gpuProcessIdentifier] };
    let before = DRAWS.replace(now);
    if before != 0 && before != now {
        WATCHED.with_borrow_mut(|watched| watched.values_mut().for_each(|page| page.doubt = true));
    }
}

/// Nobody sees a page that is hidden, covered, or on another desktop.
fn in_sight(web: &WKWebView) -> bool {
    let seen = |window: Retained<NSWindow>| window.occlusionState().contains(NSWindowOcclusionState::Visible);
    !web.isHiddenOrHasHiddenAncestor() && web.window().is_some_and(seen)
}

fn ask(id: &str, web: &Retained<WKWebView>) {
    if !in_sight(web) {
        return;
    }
    let now = Instant::now();
    if !WATCHED.with_borrow_mut(|watched| watched.entry(id.to_owned()).or_insert(Watch::NEW).asks(now)) {
        return;
    }
    let mtm = MainThreadMarker::new().expect("web views belong to the main thread");
    // Not held: a page that is closed meanwhile has to be gone.
    let (id, page) = (id.to_owned(), Weak::from_retained(web));
    let answered = RcBlock::new(move |answer: *mut AnyObject, _: *mut NSError| {
        // SAFETY: nothing, or an object that is alive for this call.
        let drawn = unsafe { answer.as_ref() }
            .and_then(|answer| answer.downcast_ref::<NSNumber>())
            .map(|number| number.as_bool());
        let due = WATCHED.with_borrow_mut(|watched| {
            watched
                .get_mut(&id)
                .is_some_and(|watch| watch.hears(drawn, Instant::now()))
        });
        if let (true, Some(web)) = (due, page.load()) {
            eprintln!("[shell] {id} is not drawn any more, its page gets another process");
            renew(&web);
        }
    });
    // SAFETY: on the main thread; the script takes nothing and gives a boolean or nothing.
    unsafe {
        web.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler(
            &NSString::from_str(DOT),
            None,
            None,
            &WKContentWorld::defaultClientWorld(mtm),
            Some(&answered),
        );
    }
}

/// Ends the process of the page. Whoever is told of it loads the page again, and if nobody does, it is done here.
/// WebKit has no public way to end it.
fn renew(web: &WKWebView) {
    if !web.respondsToSelector(sel!(_killWebContentProcessAndResetState)) {
        eprintln!("this WebKit cannot give the page another process");
        return;
    }
    // SAFETY: on the main thread; it takes nothing and gives nothing.
    unsafe {
        let () = msg_send![web, _killWebContentProcessAndResetState];
        if !web.isLoading() {
            web.reload();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn after(start: Instant, seconds: u64) -> Instant {
        start + Duration::from_secs(seconds)
    }

    #[test]
    fn a_page_is_asked_until_it_was_seen_drawn_and_then_only_after_a_drawing_process_has_ended() {
        let (mut page, start) = (Watch::NEW, Instant::now());
        assert!(page.asks(start));
        assert!(!page.asks(after(start, 2)), "its answer has not come yet");
        assert!(!page.hears(None, after(start, 3)), "it got no frames");
        assert!(page.asks(after(start, 4)) && !page.hears(Some(true), after(start, 4)));
        assert!(!page.asks(after(start, 6)) && !page.asks(after(start, 6000)));
        page.doubt = true;
        assert!(page.asks(after(start, 6001)));
    }

    #[test]
    fn only_dots_that_are_missing_one_after_the_other_count() {
        let (mut page, now) = (Watch::NEW, Instant::now());
        for drawn in [
            Some(false),
            Some(false),
            Some(true),
            Some(false),
            Some(false),
            None,
            Some(false),
            Some(false),
        ] {
            assert!(!page.hears(drawn, now), "a dot came, or nothing was known, in between");
        }
        assert!(page.hears(Some(false), now));
    }

    #[test]
    fn a_page_that_is_never_drawn_is_not_loaded_without_end() {
        let (mut page, start) = (Watch::NEW, Instant::now());
        let renewed = (0..180)
            .step_by(2)
            .filter(|&seconds| page.hears(Some(false), after(start, seconds)))
            .count();
        assert_eq!(renewed, 3, "once a minute at most");
    }

    #[test]
    fn an_answer_that_never_comes_does_not_end_the_watch() {
        let (mut page, start) = (Watch::NEW, Instant::now());
        assert!(page.asks(start) && !page.asks(after(start, 59)) && page.asks(after(start, 60)));
    }
}
