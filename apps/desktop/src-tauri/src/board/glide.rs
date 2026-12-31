//! How a board that was thrown comes to rest: it goes on with the speed it had and is caught by a spring at the
//! place where it ends. The place at a moment is worked out from the time that has passed, never from the step
//! before, so it is the same on a screen with 60 and with 120 pictures a second, and after one that was missed.

use std::collections::VecDeque;
use std::f64::consts::TAU;

use super::geometry::Point;

/// A hand that stood still this long before it let go has not thrown anything (seconds).
const STOOD_STILL: f64 = 0.09;
/// Of a speed per millisecond this much is left after each: how far something goes that slows down by itself.
const KEEPS: f64 = 0.99;
/// How long the spring takes for one swing (seconds).
const SWING: f64 = 0.4;
/// Faster than this it swings a little past its place, slower not at all (units a second).
const THROWN: f64 = 300.0;
/// Past its place, and so past the edge of the screen, it goes at most this far.
const MOST_PAST: f64 = 24.0;
/// It rests when it is this near and this slow.
const NEAR: f64 = 0.3;
const SLOW: f64 = 6.0;

/// Where the pointer was in the last moments, while it holds the board. It is looked at once per picture of the
/// screen, also when it has not moved: that is how a hand stands still.
#[derive(Default)]
pub struct Track(VecDeque<(f64, Point)>);

impl Track {
    pub fn add(&mut self, seconds: f64, at: Point) {
        self.0.push_back((seconds, at));
        while self.0.front().is_some_and(|(first, _)| seconds - first > STOOD_STILL) {
            self.0.pop_front();
        }
    }

    /// Units a second when it was let go.
    pub fn speed(&self) -> Point {
        let (Some((first, from)), Some((last, to))) = (self.0.front(), self.0.back()) else {
            return Point::default();
        };
        let took = last - first;
        if took < 0.004 {
            return Point::default();
        }
        Point {
            x: (to.x - from.x) / took,
            y: (to.y - from.y) / took,
        }
    }
}

/// How far something goes on with this speed when nothing stops it.
pub fn further(speed: Point) -> Point {
    let far = |speed: f64| speed / 1000.0 * KEEPS / (1.0 - KEEPS);
    Point {
        x: far(speed.x),
        y: far(speed.y),
    }
}

/// One direction of a spring that starts away from its place with some speed.
#[derive(Clone, Copy, Debug)]
struct Spring {
    /// From its place, at the beginning.
    away: f64,
    speed: f64,
    /// 1 comes to rest without swinging past, less swings.
    damping: f64,
}

impl Spring {
    /// So that it goes past its place by no more than `most` it is slowed down before.
    fn new(away: f64, speed: f64, damping: f64, most: f64) -> Self {
        let mut spring = Self { away, speed, damping };
        while spring.past() > most {
            spring.speed *= 0.9;
        }
        spring
    }

    /// Where it is, from its place, and how fast.
    fn at(&self, seconds: f64) -> (f64, f64) {
        let pull = TAU / SWING;
        let (away, speed) = (self.away, self.speed);
        if self.damping >= 1.0 {
            let fades = (-pull * seconds).exp();
            let push = speed + pull * away;
            return (fades * (away + push * seconds), fades * (speed - pull * push * seconds));
        }
        let fades = (-self.damping * pull * seconds).exp();
        let bent = (1.0 - self.damping * self.damping).sqrt();
        let (sin, cos) = (pull * bent * seconds).sin_cos();
        let push = (speed + self.damping * pull * away) / (pull * bent);
        (
            fades * (away * cos + push * sin),
            fades * (speed * cos - (self.damping * speed + pull * away) / bent * sin),
        )
    }

    /// How far it goes beyond its place, seen from where it starts.
    fn past(&self) -> f64 {
        let side = if self.away == 0.0 { -self.speed } else { self.away }.signum();
        (1..=120)
            .map(|n| -side * self.at(f64::from(n) * SWING / 60.0).0)
            .fold(0.0, f64::max)
    }
}

/// The way of the board from where it was let go to where it ends.
#[derive(Clone, Copy, Debug)]
pub struct Glide {
    to: Point,
    x: Spring,
    y: Spring,
}

impl Glide {
    pub fn new(from: Point, to: Point, speed: Point) -> Self {
        let damping = if speed.x.hypot(speed.y) > THROWN { 0.82 } else { 1.0 };
        Self {
            to,
            x: Spring::new(from.x - to.x, speed.x, damping, MOST_PAST),
            y: Spring::new(from.y - to.y, speed.y, damping, MOST_PAST),
        }
    }

    /// Where the board is so long after it was let go, and whether it rests there.
    pub fn at(&self, seconds: f64) -> (Point, bool) {
        let ((x, over_x), (y, over_y)) = (self.x.at(seconds), self.y.at(seconds));
        let rests = x.abs() < NEAR && y.abs() < NEAR && over_x.abs() < SLOW && over_y.abs() < SLOW;
        if rests {
            return (self.to, true);
        }
        let at = Point {
            x: self.to.x + x,
            y: self.to.y + y,
        };
        (at, false)
    }
}

/// How far a card has come on its way to a new place, of the time that takes: the curve of the page (`--sp`), so
/// that the glass under a card moves with what is written on it.
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
pub fn eased(part: f64) -> f64 {
    const CURVE: [(f64, f64); 9] = [
        (0.0, 0.0),
        (0.026, 0.035),
        (0.056, 0.13),
        (0.165, 0.55),
        (0.225, 0.72),
        (0.296, 0.84),
        (0.39, 0.93),
        (0.53, 0.98),
        (1.0, 1.0),
    ];
    let part = part.clamp(0.0, 1.0);
    let after = CURVE.iter().position(|(at, _)| *at >= part).unwrap_or(8).max(1);
    let ((a, from), (b, to)) = (CURVE[after - 1], CURVE[after]);
    from + (to - from) * (part - a) / (b - a)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(x: f64, y: f64) -> Point {
        Point { x, y }
    }

    /// A screen: tells the time so many times a second, and now and then misses one.
    fn pictures(a_second: f64, misses: bool) -> impl Iterator<Item = f64> {
        (1..)
            .filter(move |n| !misses || n % 7 != 3)
            .map(move |n| f64::from(n) / a_second)
    }

    fn seen(glide: &Glide, times: impl Iterator<Item = f64>) -> Vec<(f64, Point)> {
        let mut all = Vec::new();
        for time in times.take(2000) {
            let (at, rests) = glide.at(time);
            all.push((time, at));
            if rests {
                break;
            }
        }
        all
    }

    #[test]
    fn a_throw_is_the_same_way_with_60_and_120_pictures_a_second() {
        let glide = Glide::new(p(1200.0, 700.0), p(2272.0, 923.0), p(3200.0, 500.0));
        let slow = seen(&glide, pictures(60.0, false));
        let fast = seen(&glide, pictures(120.0, false));
        assert!(fast.len() > slow.len() * 2 - 4);
        for (n, (time, at)) in slow.iter().enumerate().take(slow.len() - 2) {
            let (other_time, other) = fast[2 * n + 1];
            assert!((time - other_time).abs() < 1e-9);
            assert!(
                (at.x - other.x).abs() < 1e-6 && (at.y - other.y).abs() < 1e-6,
                "at {time}"
            );
        }
        for (times, name) in [
            (slow, "60"),
            (fast, "120"),
            (seen(&glide, pictures(60.0, true)), "missed"),
        ] {
            let (time, at) = *times.last().unwrap();
            assert_eq!(at, p(2272.0, 923.0), "{name}");
            assert!((0.3..1.0).contains(&time), "{name} took {time}");
        }
    }

    #[test]
    fn it_goes_on_with_the_speed_it_had() {
        for speed in [p(2400.0, -900.0), p(-1000.0, 0.0), p(120.0, 60.0), p(0.0, 0.0)] {
            let from = p(1000.0, 600.0);
            let far = further(speed);
            let glide = Glide::new(from, p(from.x + far.x, from.y + far.y), speed);
            // The first picture of a screen with 120 a second, and of one with 60.
            for step in [1.0 / 120.0, 1.0 / 60.0] {
                let (at, _) = glide.at(step);
                let (dx, dy) = ((at.x - from.x) / step, (at.y - from.y) / step);
                assert!((dx - speed.x).abs() <= speed.x.abs() * 0.16 + 1.0, "{speed:?}: {dx}");
                assert!((dy - speed.y).abs() <= speed.y.abs() * 0.16 + 1.0, "{speed:?}: {dy}");
            }
        }
    }

    #[test]
    fn it_never_jumps() {
        let glide = Glide::new(p(1200.0, 700.0), p(14.0, 44.0), p(-4000.0, -1500.0));
        for a_second in [60.0, 120.0] {
            let all = seen(&glide, pictures(a_second, false));
            let steps: Vec<f64> = all.windows(2).map(|two| two[1].1.x - two[0].1.x).collect();
            for two in steps.windows(2) {
                assert!((two[1] - two[0]).abs() < 4000.0 / a_second * 0.35, "{two:?}");
            }
        }
    }

    #[test]
    fn past_the_edge_it_goes_only_a_little() {
        // Close to the edge and very fast: as from a trackpad.
        for (from, speed) in [(2000.0, 9000.0), (2260.0, 5000.0), (2272.0, 8000.0), (900.0, 12_000.0)] {
            let glide = Glide::new(p(from, 500.0), p(2272.0, 500.0), p(speed, 0.0));
            let most = seen(&glide, pictures(240.0, false))
                .iter()
                .fold(0.0, |most: f64, (_, at)| most.max(at.x));
            assert!(most <= 2272.0 + MOST_PAST + 0.5, "from {from} at {speed}: {most}");
        }
        // Put down gently it does not swing at all.
        let glide = Glide::new(p(2230.0, 500.0), p(2272.0, 500.0), p(40.0, 0.0));
        assert!(seen(&glide, pictures(240.0, false))
            .iter()
            .all(|(_, at)| at.x <= 2272.0 + NEAR));
    }

    #[test]
    fn a_hand_that_stood_still_has_not_thrown() {
        let mut track = Track::default();
        for n in 0..10 {
            track.add(f64::from(n) / 120.0, p(f64::from(n) * 10.0, 0.0));
        }
        assert!((track.speed().x - 1200.0).abs() < 1.0);
        // Still held, but not moved any more: every look at the pointer finds it in the same place.
        for n in 10..24 {
            track.add(f64::from(n) / 120.0, p(90.0, 0.0));
        }
        assert_eq!(track.speed(), Point::default());
        assert_eq!(Track::default().speed(), Point::default());
    }

    #[test]
    fn the_curve_of_the_page() {
        assert_eq!((eased(-1.0), eased(0.0), eased(1.0), eased(2.0)), (0.0, 0.0, 1.0, 1.0));
        assert!((eased(0.165) - 0.55).abs() < 1e-9);
        assert!((eased(0.11) - 0.34).abs() < 0.01);
        assert!((0..1000).all(|n| eased(f64::from(n + 1) / 1000.0) >= eased(f64::from(n) / 1000.0)));
    }
}
