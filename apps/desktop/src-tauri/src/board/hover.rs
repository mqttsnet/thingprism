//! When the glance is there: the pointer over the icon calls it, leaving it lets it go, a click keeps it. Only
//! what happens and when; the window and the clock are somewhere else.

use std::time::Duration;

/// Somebody who only passes the icon on the way to another one sees nothing.
const CALLS: Duration = Duration::from_millis(140);
/// Time to get from the icon to the glance.
const LETS_GO: Duration = Duration::from_millis(220);

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Sign {
    /// The pointer is over the icon; `calls`: that is to show the glance.
    OnIcon {
        calls: bool,
    },
    OffIcon,
    OnGlance,
    OffGlance,
    Clicked,
    /// Escape, a click somewhere else, the menu of the icon, or something in the glance was chosen.
    Gone,
}

/// Look again after this time, with this number.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Wait {
    pub time: Duration,
    pub number: u64,
}

#[derive(Debug, Default)]
pub struct Hover {
    pub shown: bool,
    /// It stays when the pointer leaves.
    pub pinned: bool,
    /// What is to happen when the time is over, and the number of that wait; an older one counts no more.
    next: Option<bool>,
    number: u64,
}

impl Hover {
    pub fn sees(&mut self, sign: Sign) -> Option<Wait> {
        let (wanted, time) = match sign {
            Sign::OnIcon { calls: true } if !self.shown => (true, CALLS),
            Sign::OffIcon | Sign::OffGlance if !self.pinned => (false, LETS_GO),
            Sign::OnIcon { .. } | Sign::OnGlance | Sign::OffIcon | Sign::OffGlance => {
                self.next = None;
                return None;
            }
            Sign::Clicked => {
                self.next = None;
                self.pinned = !self.pinned;
                self.shown = self.pinned;
                return None;
            }
            Sign::Gone => {
                self.next = None;
                (self.pinned, self.shown) = (false, false);
                return None;
            }
        };
        self.next = Some(wanted);
        self.number += 1;
        Some(Wait {
            time,
            number: self.number,
        })
    }

    /// The time is over. `over`: the pointer is over the icon or the glance after all.
    pub fn due(&mut self, number: u64, over: bool) {
        if number != self.number {
            return;
        }
        match self.next.take() {
            Some(true) => self.shown = true,
            Some(false) if !over => self.shown = false,
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CALL: Sign = Sign::OnIcon { calls: true };

    fn wait(hover: &mut Hover, sign: Sign) -> u64 {
        hover.sees(sign).expect("waits").number
    }

    #[test]
    fn it_comes_and_goes_with_the_pointer() {
        let mut hover = Hover::default();
        let wait = hover.sees(CALL).unwrap();
        assert_eq!((wait.time.as_millis(), hover.shown), (140, false));
        hover.due(wait.number, true);
        assert!(hover.shown && !hover.pinned);
        let wait = hover.sees(Sign::OffIcon).unwrap();
        assert_eq!((wait.time.as_millis(), hover.shown), (220, true));
        hover.due(wait.number, false);
        assert!(!hover.shown);
    }

    #[test]
    fn a_pointer_that_only_passes_calls_nothing() {
        let mut hover = Hover::default();
        let first = wait(&mut hover, CALL);
        let second = wait(&mut hover, Sign::OffIcon);
        hover.due(first, false);
        assert!(!hover.shown);
        hover.due(second, false);
        assert!(!hover.shown);
    }

    #[test]
    fn from_the_icon_to_the_glance_it_stays() {
        let mut hover = Hover::default();
        let number = wait(&mut hover, CALL);
        hover.due(number, true);
        let number = wait(&mut hover, Sign::OffIcon);
        assert_eq!(hover.sees(Sign::OnGlance), None);
        hover.due(number, true);
        assert!(hover.shown);
        // Nobody has said that the pointer is over it, but it is.
        let number = wait(&mut hover, Sign::OffIcon);
        hover.due(number, true);
        assert!(hover.shown);
        let number = wait(&mut hover, Sign::OffGlance);
        hover.due(number, false);
        assert!(!hover.shown);
    }

    #[test]
    fn a_click_keeps_it_and_another_one_takes_it_away() {
        let mut hover = Hover::default();
        let number = wait(&mut hover, CALL);
        // Faster than it could come.
        hover.sees(Sign::Clicked);
        hover.due(number, true);
        assert!(hover.shown && hover.pinned);
        assert_eq!(hover.sees(Sign::OffIcon), None);
        assert_eq!(hover.sees(Sign::OffGlance), None);
        assert!(hover.shown);
        hover.sees(Sign::Clicked);
        assert!(!hover.shown && !hover.pinned);

        hover.sees(Sign::Clicked);
        hover.sees(Sign::Gone);
        assert!(!hover.shown && !hover.pinned);
    }

    #[test]
    fn where_the_pointer_is_not_to_call_it_a_click_still_does() {
        let mut hover = Hover::default();
        assert_eq!(hover.sees(Sign::OnIcon { calls: false }), None);
        hover.sees(Sign::Clicked);
        assert!(hover.shown && hover.pinned);
    }
}
