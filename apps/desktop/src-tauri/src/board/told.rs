//! What the pages may tell about the board, and how much of it. The main page fills it, the board's own small
//! page says how large it is and what was clicked. Both are looked at here before anything is done with it: text
//! has a limit, numbers have limits, and what is passed on is data and never a script.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::geometry::Rect;

/// The facts, the look and the glance, each as text.
const MOST_TEXT: usize = 64 * 1024;
const MOST_TOOLTIP: usize = 200;
const MOST_CARDS: usize = 40;
/// Of a window of the board, in CSS pixels.
const MOST_WIDE: f64 = 4000.0;
const LONGEST_ID: usize = 64;
const LONGEST_PAGE: usize = 40;

/// What `board_fill` brings. The facts and everything the shell does not know in `look` and `glance` are passed on
/// to the board's page as they are.
#[derive(Clone, Debug, Default)]
pub struct Filled {
    /// None: nobody is signed in, nothing is shown.
    pub content: Option<Value>,
    pub look: Look,
    pub glance: Glance,
    look_as_told: Value,
    glance_as_told: Value,
}

/// How the board looks and behaves, as far as that is the shell's part.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Look {
    pub on: bool,
    /// How much of what is behind a card is seen, 0 to 90.
    pub clear: f64,
    pub colour: Colour,
    pub top: bool,
    pub hide_in_full_screen: bool,
    pub click_through: bool,
    /// The person chose less motion.
    pub still: bool,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Colour {
    Light,
    Dark,
    /// Follows the system.
    #[default]
    #[serde(other)]
    Auto,
}

/// What is by the icon in the menu bar.
#[derive(Clone, Debug, Default, Deserialize, PartialEq)]
#[serde(default)]
pub struct Glance {
    /// The pointer over the icon shows it.
    pub hover: bool,
    pub beside: Beside,
    pub percent: Option<f64>,
    pub low: bool,
    pub tooltip: String,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Beside {
    Percent,
    Ring,
    #[default]
    #[serde(other)]
    None,
}

impl Filled {
    pub fn new(content: &str, look: Value, glance: Value) -> Result<Self, String> {
        for (text, what) in [
            (content.len(), "content"),
            (look.to_string().len(), "look"),
            (glance.to_string().len(), "glance"),
        ] {
            if text > MOST_TEXT {
                return Err(format!("{what} is too long: {text} bytes"));
            }
        }
        let known = |error: serde_json::Error| error.to_string();
        let mut filled = Self {
            content: match content {
                "" => None,
                text => Some(serde_json::from_str(text).map_err(known)?),
            },
            look: Look::deserialize(&look).map_err(known)?,
            glance: Glance::deserialize(&glance).map_err(known)?,
            look_as_told: look,
            glance_as_told: glance,
        };
        if filled.content.as_ref().is_some_and(|content| !content.is_object()) {
            return Err("content is not an object".to_owned());
        }
        filled.look.clear = filled.look.clear.clamp(0.0, 90.0);
        filled.glance.percent = filled.glance.percent.map(|percent| percent.clamp(0.0, 100.0));
        filled.glance.tooltip = line(&filled.glance.tooltip, MOST_TOOLTIP);
        Ok(filled)
    }

    /// What the board's page gets, with what only the shell knows.
    pub fn for_page(&self, state: PageState) -> Value {
        serde_json::json!({
            "content": self.content,
            "look": self.look_as_told,
            "glance": self.glance_as_told,
            "glass": state.glass,
            "pinned": state.pinned,
            "held": state.held,
            "side": {
                "x": if state.right { "right" } else { "left" },
                "y": if state.bottom { "bottom" } else { "top" },
            },
        })
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct PageState {
    /// The system's glass lies under the cards: the page draws none.
    pub glass: bool,
    /// The glance was clicked and stays.
    pub pinned: bool,
    /// The board is being dragged.
    pub held: bool,
    /// The corner the board hangs on.
    pub right: bool,
    pub bottom: bool,
}

/// One line of a page's text.
fn line(text: &str, most: usize) -> String {
    let line: String = text
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .take(most)
        .collect();
    line.trim().to_owned()
}

/// The size of a window of the board and where its cards are, in CSS pixels from its upper left corner.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Shape {
    pub w: f64,
    pub h: f64,
    pub cards: Vec<Card>,
}

#[derive(Clone, Debug, Deserialize, PartialEq)]
pub struct Card {
    /// The same card has the same name when it has moved.
    #[serde(default)]
    pub id: String,
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
    pub r: f64,
}

impl Card {
    pub fn rect(&self) -> Rect {
        Rect::new(self.x, self.y, self.w, self.h)
    }
}

impl Shape {
    /// Cards that are not in the window, or no cards, are not put right: the page is wrong then, and glass
    /// somewhere else on the screen would be worse than none.
    pub fn new(w: f64, h: f64, cards: Vec<Card>) -> Result<Self, String> {
        let fits = |size: f64| (1.0..=MOST_WIDE).contains(&size);
        if !fits(w) || !fits(h) {
            return Err(format!("a window of {w} by {h} is none"));
        }
        if cards.len() > MOST_CARDS {
            return Err(format!("{} cards are too many", cards.len()));
        }
        let mut shape = Self { w, h, cards };
        for (n, card) in shape.cards.iter_mut().enumerate() {
            let numbers = [card.x, card.y, card.w, card.h, card.r];
            let inside = card.x >= -1.0 && card.y >= -1.0 && card.x + card.w <= w + 1.0 && card.y + card.h <= h + 1.0;
            if !numbers.iter().all(|number| number.is_finite()) || card.w < 1.0 || card.h < 1.0 || !inside {
                return Err(format!("card {n} is not in the window"));
            }
            card.r = card.r.clamp(0.0, card.w.min(card.h) / 2.0);
            if card.id.is_empty() || card.id.len() > LONGEST_ID {
                card.id = format!("#{n}");
            }
        }
        Ok(shape)
    }

    /// The part of the page a window has to show: close around the cards, and what is above them, where the buttons
    /// are. The rest is clear, and a click there is meant for what lies under it.
    #[cfg_attr(not(target_os = "macos"), allow(dead_code))]
    pub fn needed(&self, edge: f64) -> Rect {
        let seen = self.body();
        let (x, right) = ((seen.x - edge).max(0.0), (seen.right() + edge).min(self.w));
        Rect::new(x, 0.0, right - x, (seen.bottom() + edge).min(self.h))
    }

    /// What is seen of the window: around all cards.
    pub fn body(&self) -> Rect {
        Rect::around(self.cards.iter().map(Card::rect)).unwrap_or(Rect::new(0.0, 0.0, self.w, self.h))
    }
}

/// What was clicked on the board or the glance.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Deed {
    /// Needs our window.
    InWindow,
    /// The main page does it where nobody sees it.
    Quietly,
    /// The board goes; the shell does not wait for the page with that.
    Off,
}

/// None: nothing the board's page may ask for. Whether there is such an account or window the main page knows.
pub fn deed(what: &str) -> Option<Deed> {
    let named = |name: &str, most: usize, allowed: fn(char) -> bool, deed: Deed| {
        (!name.is_empty() && name.len() <= most && name.chars().all(allowed)).then_some(deed)
    };
    let of_an_id: fn(char) -> bool = |c| c.is_ascii_alphanumeric() || c == '-';
    match what {
        "open" | "edit" => Some(Deed::InWindow),
        "fold" | "on" => Some(Deed::Quietly),
        "off" => Some(Deed::Off),
        _ => match what.split_once(':')? {
            // That window comes up instead of ours.
            ("window", id) => named(id, LONGEST_ID, of_an_id, Deed::Quietly),
            ("account", id) => named(id, LONGEST_ID, of_an_id, Deed::InWindow),
            ("page", name) => named(
                name,
                LONGEST_PAGE,
                |c| c.is_ascii_lowercase() || c == '-',
                Deed::InWindow,
            ),
            _ => None,
        },
    }
}

/// The names people gave, by the key they stand under in the facts (`features/board/content.ts`).
const NAMES: [&str; 5] = ["name", "use", "next", "place", "proxy"];

/// The facts without the names in them, for a computer nobody sits at.
pub fn without_names(content: &Value) -> Value {
    fn hide(value: &mut Value) {
        match value {
            Value::Object(fields) => {
                for (key, value) in fields {
                    if NAMES.contains(&key.as_str()) && value.is_string() {
                        *value = Value::from("");
                    } else {
                        hide(value);
                    }
                }
            }
            Value::Array(all) => all.iter_mut().for_each(hide),
            _ => {}
        }
    }
    let mut content = content.clone();
    hide(&mut content);
    if let Some(fields) = content.as_object_mut() {
        fields.insert("locked".to_owned(), Value::from(true));
    }
    content
}

/// Which account is how: when that changes, somebody who looks at a widget should see it soon.
#[derive(Clone, Debug, Default, PartialEq, Serialize)]
pub struct States(Vec<(String, String)>);

pub fn states(content: &Value) -> States {
    let text = |account: &Value, key: &str| account[key].as_str().unwrap_or_default().to_owned();
    let mut all: Vec<_> = content["accounts"]
        .as_array()
        .into_iter()
        .flatten()
        .map(|account| (text(account, "id"), text(account, "state")))
        .collect();
    all.sort_unstable();
    States(all)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn what_the_shell_does_not_know_reaches_the_page_all_the_same() {
        let look = json!({ "on": true, "shape": "pill", "clear": 300, "colour": "sepia", "top": true, "new": [1] });
        let glance = json!({ "hover": true, "beside": "ring", "percent": -4, "low": true, "tooltip": "a\nb", "x": 1 });
        let filled = Filled::new(r#"{"v": 1, "later": {"a": 2}}"#, look.clone(), glance.clone()).unwrap();
        assert_eq!((filled.look.clear, filled.look.colour), (90.0, Colour::Auto));
        assert!(filled.look.on && filled.look.top && !filled.look.still);
        assert_eq!((filled.glance.percent, filled.glance.beside), (Some(0.0), Beside::Ring));
        assert_eq!(filled.glance.tooltip, "a b");
        let page = filled.for_page(PageState {
            glass: true,
            right: true,
            ..PageState::default()
        });
        assert_eq!((&page["look"], &page["glance"]), (&look, &glance));
        assert_eq!(page["content"]["later"]["a"], 2);
        assert_eq!(page["side"], json!({ "x": "right", "y": "top" }));
        assert_eq!((&page["glass"], &page["pinned"]), (&json!(true), &json!(false)));
    }

    #[test]
    fn a_page_cannot_send_anything_else() {
        let none = || json!({});
        assert!(Filled::new("", none(), none()).unwrap().content.is_none());
        for wrong in ["{", "[]", "1", "alert(1)", "null"] {
            assert!(Filled::new(wrong, none(), none()).is_err(), "{wrong}");
        }
        let long = json!({ "text": "x".repeat(MOST_TEXT) }).to_string();
        assert!(Filled::new(&long, none(), none()).is_err());
        assert!(Filled::new("{}", json!({ "items": "x".repeat(MOST_TEXT) }), none()).is_err());
        assert!(Filled::new("{}", none(), json!({ "x": "x".repeat(MOST_TEXT) })).is_err());
        assert!(Filled::new("{}", json!([]), json!("x")).is_err());
    }

    fn card(x: f64, y: f64, w: f64, h: f64, r: f64) -> Card {
        serde_json::from_value(json!({ "x": x, "y": y, "w": w, "h": h, "r": r })).unwrap()
    }

    #[test]
    fn glass_lies_only_inside_the_window() {
        let shape = Shape::new(300.0, 200.0, vec![card(10.0, 30.0, 132.0, 132.0, 500.0)]).unwrap();
        assert_eq!((shape.cards[0].r, shape.cards[0].id.as_str()), (66.0, "#0"));
        assert_eq!(shape.body(), Rect::new(10.0, 30.0, 132.0, 132.0));
        assert_eq!(shape.needed(6.0), Rect::new(4.0, 0.0, 144.0, 168.0));
        assert_eq!(shape.needed(500.0), Rect::new(0.0, 0.0, 300.0, 200.0));
        assert_eq!(
            Shape::new(300.0, 200.0, vec![]).unwrap().body(),
            Rect::new(0.0, 0.0, 300.0, 200.0)
        );

        for (w, h) in [
            (0.0, 10.0),
            (f64::NAN, 10.0),
            (10.0, f64::INFINITY),
            (9000.0, 10.0),
            (-5.0, 5.0),
        ] {
            assert!(Shape::new(w, h, vec![]).is_err(), "{w} {h}");
        }
        for wrong in [
            card(-20.0, 0.0, 50.0, 50.0, 1.0),
            card(260.0, 0.0, 50.0, 50.0, 1.0),
            card(0.0, 180.0, 50.0, 50.0, 1.0),
            card(0.0, 0.0, 0.0, 50.0, 1.0),
        ] {
            assert!(Shape::new(300.0, 200.0, vec![wrong.clone()]).is_err(), "{wrong:?}");
        }
        assert!(Shape::new(300.0, 200.0, vec![card(0.0, 0.0, 9.0, 9.0, 1.0); 41]).is_err());
    }

    #[test]
    fn only_what_the_board_has_buttons_for() {
        assert_eq!(deed("open"), Some(Deed::InWindow));
        assert_eq!(deed("fold"), Some(Deed::Quietly));
        assert_eq!(deed("off"), Some(Deed::Off));
        assert_eq!(
            deed("account:019b2f0e-7c1a-7000-8000-000000000001"),
            Some(Deed::InWindow)
        );
        assert_eq!(deed("page:pools-all"), Some(Deed::InWindow));
        assert_eq!(deed("window:019b2f0e-7c1a-7000-8000-000000000002"), Some(Deed::Quietly));
        for wrong in [
            "",
            "quit",
            "account:",
            "window:a b",
            "account:../x",
            "window:'",
            "page:Pools",
            "page:/etc",
            "shell:quit",
            "open:1",
        ] {
            assert_eq!(deed(wrong), None, "{wrong}");
        }
        assert_eq!(deed(&format!("account:{}", "a".repeat(65))), None);
        assert_eq!(deed(&format!("page:{}", "a".repeat(41))), None);
    }

    #[test]
    fn while_locked_the_numbers_stay_and_the_names_go() {
        let content = json!({
            "v": 1,
            "accounts": [{ "id": "a1", "name": "公司", "vendor": "claude", "use": "手机端", "proxy": "东京",
                           "quotas": [{ "label": "5 小时", "left": 81 }], "state": "ok" }],
            "pools": [{ "id": "p", "name": "主力池", "next": "公司", "left": 40, "members": [{ "id": "a1", "left": 81 }] }],
            "proxies": [{ "id": "x", "name": "东京", "country": "jp", "place": "Tokyo", "ms": 80 }],
            "windows": [{ "id": "w", "name": "手机端", "account": "a1", "state": "busy" }],
        });
        let hidden = without_names(&content);
        let text = hidden.to_string();
        for name in ["公司", "手机端", "东京", "主力池", "Tokyo"] {
            assert!(!text.contains(name), "{name}");
        }
        assert_eq!(hidden["locked"], true);
        assert_eq!(hidden["accounts"][0]["quotas"][0]["left"], 81);
        assert_eq!(hidden["accounts"][0]["vendor"], "claude");
        assert_eq!(hidden["windows"][0]["state"], "busy");
    }

    #[test]
    fn a_new_state_is_seen_and_another_order_is_not() {
        let of = |all: Value| states(&json!({ "accounts": all }));
        let before = of(json!([{ "id": "a", "state": "ok", "left": 1 }, { "id": "b", "state": "low" }]));
        assert_eq!(
            of(json!([{ "id": "b", "state": "low" }, { "id": "a", "state": "ok", "left": 2 }])),
            before
        );
        assert_ne!(
            of(json!([{ "id": "b", "state": "out" }, { "id": "a", "state": "ok" }])),
            before
        );
        assert_eq!(states(&json!({ "accounts": 5 })), States::default());
    }
}
