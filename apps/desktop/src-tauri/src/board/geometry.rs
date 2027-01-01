//! Where a board may lie: screens, edges and corners. Only numbers, no window: every rule here is tried with
//! one screen, two, one above the other, and one that is gone.
//!
//! Places are counted from the top left corner of the first screen, downwards, in the unit the system moves
//! windows in: points on macOS, pixels elsewhere (`Screen::unit` says how many of them a CSS pixel has).

use serde::{Deserialize, Serialize};

/// Between the cards and the edge of the screen.
pub const GAP: f64 = 14.0;
/// An edge draws the board to itself from this far.
const PULL: f64 = 70.0;
/// Between the icon in the menu bar and the glance. Its window reaches no further (`glanceMargin` of the page), or it
/// would take the clicks on the icon.
const UNDER_ICON: f64 = 6.0;
/// Between a taskbar below and the glance, as Windows has it with its own.
const ABOVE_BAR: f64 = 12.0;
/// The glance keeps this far from the sides of the screen.
const BESIDE_GLANCE: f64 = 12.0;

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Point {
    pub x: f64,
    pub y: f64,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

impl Rect {
    pub const fn new(x: f64, y: f64, w: f64, h: f64) -> Self {
        Self { x, y, w, h }
    }

    pub fn right(&self) -> f64 {
        self.x + self.w
    }

    pub fn bottom(&self) -> f64 {
        self.y + self.h
    }

    pub fn centre(&self) -> Point {
        Point {
            x: self.x + self.w / 2.0,
            y: self.y + self.h / 2.0,
        }
    }

    pub fn holds(&self, point: Point) -> bool {
        point.x >= self.x && point.x < self.right() && point.y >= self.y && point.y < self.bottom()
    }

    /// How far a point is outside of it.
    fn away(&self, point: Point) -> f64 {
        let x = (self.x - point.x).max(point.x - self.right()).max(0.0);
        let y = (self.y - point.y).max(point.y - self.bottom()).max(0.0);
        x.hypot(y)
    }

    /// The smallest one around all of them.
    pub fn around(all: impl IntoIterator<Item = Self>) -> Option<Self> {
        all.into_iter().reduce(|a, b| {
            let (x, y) = (a.x.min(b.x), a.y.min(b.y));
            Self::new(x, y, a.right().max(b.right()) - x, a.bottom().max(b.bottom()) - y)
        })
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Screen {
    /// The same screen has the same name tomorrow.
    pub id: String,
    pub whole: Rect,
    /// Without the menu bar, the Dock or the taskbar.
    pub visible: Rect,
    /// How many of the system's units a CSS pixel has.
    pub unit: f64,
}

/// Where the upper left corner of the board may be, so that all of it is seen.
#[derive(Clone, Copy, Debug)]
struct Limits {
    left: f64,
    top: f64,
    right: f64,
    bottom: f64,
}

impl Limits {
    /// A board that is larger than the screen begins at its upper left corner.
    fn new(screen: &Screen, w: f64, h: f64) -> Self {
        let (seen, gap) = (screen.visible, GAP * screen.unit);
        let (left, top) = (seen.x + gap, seen.y + gap);
        Self {
            left,
            top,
            right: (seen.right() - gap - w).max(left),
            bottom: (seen.bottom() - gap - h).max(top),
        }
    }

    fn inside(&self, at: Point) -> Point {
        Point {
            x: at.x.clamp(self.left, self.right),
            y: at.y.clamp(self.top, self.bottom),
        }
    }
}

/// An edge that is near draws it; the nearer one when both are.
fn drawn(at: f64, low: f64, high: f64, pull: f64) -> f64 {
    let (to_low, to_high) = (at - low, high - at);
    if to_low.min(to_high) >= pull {
        at
    } else if to_low <= to_high {
        low
    } else {
        high
    }
}

/// The screen a point is on, or the one nearest to it.
pub fn screen_at(screens: &[Screen], point: Point) -> Option<&Screen> {
    screens
        .iter()
        .min_by(|a, b| a.whole.away(point).total_cmp(&b.whole.away(point)))
}

/// Where a board ends that was let go: it goes on for `further`, on to the next screen if that is where it was
/// thrown, stays inside of what is seen there, and an edge that is near draws it.
///
/// `body` is what is seen of the board, without the invisible rest of its window.
pub fn landing(screens: &[Screen], body: Rect, further: Point) -> Option<(&Screen, Point)> {
    let thrown = Rect::new(body.x + further.x, body.y + further.y, body.w, body.h);
    let screen = screen_at(screens, thrown.centre())?;
    // On a screen with other pixels the board has another size.
    let from = screen_at(screens, body.centre()).map_or(1.0, |from| screen.unit / from.unit);
    let limits = Limits::new(screen, body.w * from, body.h * from);
    let at = limits.inside(Point {
        x: thrown.x,
        y: thrown.y,
    });
    let pull = PULL * screen.unit;
    // Whole units: a window lies on no half pixel, and would be put right again and again.
    let at = Point {
        x: drawn(at.x, limits.left, limits.right, pull).round(),
        y: drawn(at.y, limits.top, limits.bottom, pull).round(),
    };
    Some((screen, at))
}

/// The corner of the screen a board hangs on.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Corner {
    pub right: bool,
    pub bottom: bool,
}

/// Where the board lies, as people think of it: on this screen, this far from that corner. So it stays in its
/// corner when it gets larger, and when the screen gets another resolution.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Place {
    pub screen: String,
    pub right: bool,
    pub bottom: bool,
    /// From the cards to the edges of what is seen of the screen, in CSS pixels.
    pub x: f64,
    pub y: f64,
}

impl Place {
    /// Where nobody has moved it yet.
    pub fn first(screen: &Screen, bottom: bool) -> Self {
        Self {
            screen: screen.id.clone(),
            right: true,
            bottom,
            x: GAP,
            y: GAP,
        }
    }

    pub fn corner(&self) -> Corner {
        Corner {
            right: self.right,
            bottom: self.bottom,
        }
    }

    pub fn of(screen: &Screen, body: Rect) -> Self {
        let (seen, centre) = (screen.visible, body.centre());
        let (right, bottom) = (centre.x > seen.centre().x, centre.y > seen.centre().y);
        let x = if right {
            seen.right() - body.right()
        } else {
            body.x - seen.x
        };
        let y = if bottom {
            seen.bottom() - body.bottom()
        } else {
            body.y - seen.y
        };
        Self {
            screen: screen.id.clone(),
            right,
            bottom,
            x: x / screen.unit,
            y: y / screen.unit,
        }
    }

    /// Where a board of this size (in CSS pixels) lies now. When its screen is gone, in the same corner of the
    /// first one.
    pub fn on(&self, screens: &[Screen], w: f64, h: f64) -> Option<Rect> {
        let screen = screens
            .iter()
            .find(|screen| screen.id == self.screen)
            .or(screens.first())?;
        let (seen, unit) = (screen.visible, screen.unit);
        let (w, h) = (w * unit, h * unit);
        // Written by us, but read from a file.
        let gap = |gap: f64| if gap.is_finite() { gap * unit } else { GAP * unit };
        let x = if self.right {
            seen.right() - gap(self.x) - w
        } else {
            seen.x + gap(self.x)
        };
        let y = if self.bottom {
            seen.bottom() - gap(self.y) - h
        } else {
            seen.y + gap(self.y)
        };
        let at = Limits::new(screen, w, h).inside(Point { x, y });
        Some(Rect::new(at.x, at.y, w, h))
    }
}

/// How many arrangements of screens are remembered: the desk at home, the one at work, without any.
const MOST_SETUPS: usize = 8;

/// The places of the board, one for every arrangement of screens, the one used last at the end.
#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(transparent)]
pub struct Places(Vec<(String, Place)>);

impl Places {
    /// The same screens are the same arrangement, in whatever order the system names them.
    fn setup(screens: &[Screen]) -> String {
        let mut ids: Vec<&str> = screens.iter().map(|screen| screen.id.as_str()).collect();
        ids.sort_unstable();
        ids.join(" ")
    }

    pub fn get(&self, screens: &[Screen]) -> Option<&Place> {
        let setup = Self::setup(screens);
        self.0.iter().find(|(known, _)| *known == setup).map(|(_, place)| place)
    }

    pub fn keep(&mut self, screens: &[Screen], place: Place) {
        let setup = Self::setup(screens);
        self.0.retain(|(known, _)| *known != setup);
        self.0.push((setup, place));
        let too_many = self.0.len().saturating_sub(MOST_SETUPS);
        self.0.drain(..too_many);
    }
}

/// Where the glance lies: by the icon, on the side where there is room. `w` and `h` in CSS pixels.
pub fn by_the_icon(screens: &[Screen], icon: Rect, w: f64, h: f64) -> Option<Rect> {
    let screen = screen_at(screens, icon.centre())?;
    let (seen, unit) = (screen.visible, screen.unit);
    let (w, h) = (w * unit, h * unit);
    let side = BESIDE_GLANCE * unit;
    // A bar at the bottom of the screen: above it. The icon may also lie in a flyout of the taskbar.
    let above = icon.centre().y > screen.whole.centre().y;
    let y = if above {
        icon.y.min(seen.bottom()) - ABOVE_BAR * unit - h
    } else {
        icon.bottom().max(seen.y) + UNDER_ICON * unit
    };
    let (left, top) = (seen.x + side, seen.y);
    let x = (icon.centre().x - w / 2.0).clamp(left, (seen.right() - side - w).max(left));
    Some(Rect::new(x, y.clamp(top, (seen.bottom() - h).max(top)), w, h))
}

#[cfg(test)]
mod tests {
    use super::*;

    const W: f64 = 274.0;
    const H: f64 = 416.0;

    /// A Mac's screen: a menu bar of 30 above, a Dock of 87 below.
    fn screen(id: &str, x: f64, y: f64, w: f64, h: f64) -> Screen {
        Screen {
            id: id.to_owned(),
            whole: Rect::new(x, y, w, h),
            visible: Rect::new(x, y + 30.0, w, h - 117.0),
            unit: 1.0,
        }
    }

    fn one() -> Vec<Screen> {
        vec![screen("one", 0.0, 0.0, 2560.0, 1440.0)]
    }

    /// Another one to the right, smaller and lower.
    fn beside() -> Vec<Screen> {
        vec![one().remove(0), screen("two", 2560.0, 200.0, 1512.0, 982.0)]
    }

    fn above() -> Vec<Screen> {
        vec![one().remove(0), screen("top", 300.0, -1080.0, 1920.0, 1080.0)]
    }

    /// Windows: pixels, 100 % on the first screen and 200 % on the second.
    fn mixed() -> Vec<Screen> {
        let mut screens = beside();
        screens[1].unit = 2.0;
        screens
    }

    fn all_seen(screens: &[Screen], at: Point, w: f64, h: f64) -> bool {
        screens.iter().any(|screen| {
            let (seen, gap) = (screen.visible, GAP * screen.unit - 0.001);
            let (right, bottom) = (at.x + w * screen.unit, at.y + h * screen.unit);
            at.x >= seen.x + gap && at.y >= seen.y + gap && right <= seen.right() - gap && bottom <= seen.bottom() - gap
        })
    }

    #[test]
    fn a_board_that_is_let_go_stays_where_it_is() {
        let body = Rect::new(900.0, 500.0, W, H);
        let screens = one();
        let (on, at) = landing(&screens, body, Point::default()).unwrap();
        assert_eq!((on.id.as_str(), at), ("one", Point { x: 900.0, y: 500.0 }));
    }

    #[test]
    fn an_edge_that_is_near_draws_it_and_one_that_is_not_does_not() {
        let screens = one();
        let at = |x: f64, y: f64| landing(&screens, Rect::new(x, y, W, H), Point::default()).unwrap().1;
        assert_eq!(at(14.0 + 69.0, 500.0), Point { x: 14.0, y: 500.0 });
        assert_eq!(at(14.0 + 71.0, 500.0), Point { x: 85.0, y: 500.0 });
        let right = 2560.0 - 14.0 - W;
        assert_eq!(at(right - 69.0, 500.0).x, right);
        assert_eq!(at(right - 71.0, 500.0).x, right - 71.0);
        // Into the corner, under the menu bar and above the Dock.
        assert_eq!(at(60.0, 80.0), Point { x: 14.0, y: 44.0 });
        let lowest = 1353.0 - 14.0 - H;
        assert_eq!(at(60.0, 1400.0), Point { x: 14.0, y: lowest });
    }

    #[test]
    fn wherever_it_is_thrown_all_of_it_is_seen_at_the_end() {
        for screens in [one(), beside(), above(), mixed()] {
            for (x, y) in [(20.0, 60.0), (1200.0, 700.0), (2500.0, 1000.0), (-200.0, -90.0)] {
                for (dx, dy) in [
                    (9000.0, 0.0),
                    (-9000.0, 40.0),
                    (0.0, 9000.0),
                    (5.0, -9000.0),
                    (700.0, 300.0),
                ] {
                    // As large as it is on the screen where it starts.
                    let unit = screen_at(
                        &screens,
                        Point {
                            x: x + W / 2.0,
                            y: y + 190.0,
                        },
                    )
                    .unwrap()
                    .unit;
                    let body = Rect::new(x, y, W * unit, 380.0 * unit);
                    let (_, at) = landing(&screens, body, Point { x: dx, y: dy }).unwrap();
                    assert!(
                        all_seen(&screens, at, W, 380.0),
                        "{x},{y} thrown {dx},{dy} ends at {at:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn it_can_be_thrown_on_to_the_next_screen() {
        let body = Rect::new(2200.0, 600.0, W, H);
        let screens = beside();
        assert_eq!(landing(&screens, body, Point { x: 60.0, y: 0.0 }).unwrap().0.id, "one");
        let (on, at) = landing(&screens, body, Point { x: 700.0, y: 0.0 }).unwrap();
        assert_eq!((on.id.as_str(), at.x), ("two", 2900.0));

        let screens = above();
        let body = Rect::new(900.0, 60.0, W, H);
        let (on, at) = landing(&screens, body, Point { x: 0.0, y: -800.0 }).unwrap();
        assert_eq!((on.id.as_str(), at.y), ("top", -740.0));
    }

    #[test]
    fn on_a_screen_with_other_pixels_the_board_has_another_size() {
        let screens = mixed();
        let body = Rect::new(2300.0, 500.0, W, 200.0);
        let (on, at) = landing(&screens, body, Point { x: 9000.0, y: 0.0 }).unwrap();
        assert_eq!(on.id, "two");
        assert_eq!(at.x, 2560.0 + 1512.0 - 28.0 - 2.0 * W);
        assert!(all_seen(&screens, at, W, 200.0));
    }

    #[test]
    fn it_stays_in_its_corner_when_it_grows_and_when_the_screen_changes() {
        let screens = one();
        let pill = Rect::new(2560.0 - 14.0 - 200.0, 1353.0 - 14.0 - 38.0, 200.0, 38.0);
        let place = Place::of(&screens[0], pill);
        assert_eq!((place.right, place.bottom, place.x, place.y), (true, true, 14.0, 14.0));
        let open = place.on(&screens, W, H).unwrap();
        assert_eq!((open.right(), open.bottom()), (pill.right(), pill.bottom()));
        assert_eq!(place.on(&screens, 200.0, 38.0).unwrap(), pill);

        let smaller = vec![screen("one", 0.0, 0.0, 1280.0, 720.0)];
        let there = place.on(&smaller, W, H).unwrap();
        assert_eq!((there.right(), there.bottom()), (1266.0, 619.0));
    }

    #[test]
    fn it_is_not_lost_with_its_screen_and_is_back_with_it() {
        let two = beside();
        let mut places = Places::default();
        let there = Place::of(&two[1], Rect::new(2600.0, 260.0, W, H));
        places.keep(&two, there.clone());

        // Unplugged: nothing is known of this arrangement, so the same corner of what is left.
        assert_eq!(places.get(&one()), None);
        let kept = there.on(&one(), W, H).unwrap();
        assert_eq!((kept.x, kept.y), (40.0, 60.0));
        assert!(all_seen(&one(), Point { x: kept.x, y: kept.y }, W, H));

        places.keep(&one(), Place::first(&one()[0], true));
        let mut other_order = two.clone();
        other_order.reverse();
        assert_eq!(places.get(&other_order), Some(&there));
        assert_eq!(there.on(&two, W, H).unwrap(), Rect::new(2600.0, 260.0, W, H));
    }

    #[test]
    fn a_board_larger_than_the_screen_begins_at_its_corner() {
        let small = vec![screen("one", 0.0, 0.0, 800.0, 400.0)];
        let (_, at) = landing(&small, Rect::new(300.0, 100.0, 900.0, 900.0), Point::default()).unwrap();
        assert_eq!(at, Point { x: 14.0, y: 44.0 });
    }

    #[test]
    fn a_damaged_place_is_no_place_outside() {
        let place = Place {
            screen: "gone".to_owned(),
            right: false,
            bottom: true,
            x: -90_000.0,
            y: f64::NAN,
        };
        let at = place.on(&one(), W, H).unwrap();
        assert!(all_seen(&one(), Point { x: at.x, y: at.y }, W, H));
        assert_eq!(place.on(&[], W, H), None);
        assert_eq!(landing(&[], at, Point::default()), None);
    }

    #[test]
    fn only_so_many_arrangements_are_remembered() {
        let mut places = Places::default();
        for n in 0..20 {
            let screens = vec![screen(&n.to_string(), 0.0, 0.0, 1000.0, 1000.0)];
            places.keep(&screens, Place::first(&screens[0], true));
        }
        assert_eq!(places.0.len(), MOST_SETUPS);
        assert_eq!(places.0.last().unwrap().0, "19");
    }

    #[test]
    fn the_glance_hangs_under_its_icon_and_stays_on_the_screen() {
        let screens = beside();
        let icon = Rect::new(1800.0, 0.0, 40.0, 30.0);
        let at = by_the_icon(&screens, icon, 320.0, 230.0).unwrap();
        assert_eq!(at, Rect::new(1660.0, 36.0, 320.0, 230.0));
        let at = by_the_icon(&screens, Rect::new(2500.0, 0.0, 40.0, 30.0), 320.0, 230.0).unwrap();
        assert_eq!(at.right(), 2560.0 - 12.0);
        // The icon of the menu bar on the second screen.
        let at = by_the_icon(&screens, Rect::new(3000.0, 200.0, 40.0, 30.0), 320.0, 230.0).unwrap();
        assert_eq!((at.x, at.y), (2860.0, 236.0));
    }

    #[test]
    fn above_a_taskbar_at_the_bottom() {
        // Windows at 150 %: a taskbar of 72 pixels.
        let screens = vec![Screen {
            id: "a".to_owned(),
            whole: Rect::new(0.0, 0.0, 2880.0, 1800.0),
            visible: Rect::new(0.0, 0.0, 2880.0, 1728.0),
            unit: 1.5,
        }];
        let at = by_the_icon(&screens, Rect::new(2500.0, 1740.0, 36.0, 48.0), 320.0, 230.0).unwrap();
        assert_eq!((at.w, at.h, at.bottom()), (480.0, 345.0, 1728.0 - 18.0));
    }
}
