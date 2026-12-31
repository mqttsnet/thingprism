//! What the system's widgets show (macOS 14 and later). The extension in our bundle cannot ask anybody: it reads
//! one file of ours, and the system draws it again only now and then. Apple allows a widget 40 to 70 times a day, so
//! mere numbers get one in a quarter of an hour, and what somebody waits for (an account that runs out or is back,
//! the lock, signing in and out) at once.

use std::cell::{OnceCell, RefCell};
use std::ffi::{c_char, c_int, c_void, CString};
use std::io::Write;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use serde_json::Value;
use tauri::{AppHandle, Manager};

const FILE: &str = "board.json";
const EXTENSION: &str = "PlugIns/ThingPrismWidgets.appex";
const LIBRARY: &str = "Frameworks/libthingprism_widgets.dylib";
/// For mere numbers, and for a file that says the same but is no longer young.
const NOW_AND_THEN: Duration = Duration::from_secs(15 * 60);

/// The names people gave, by the key they stand under in the facts (`features/board/content.ts`).
const NAMES: [&str; 5] = ["name", "use", "next", "place", "proxy"];

/// The facts without the names in them, for a computer nobody sits at.
fn without_names(content: &Value) -> Value {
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
#[derive(Clone, Debug, Default, PartialEq)]
struct States(Vec<(String, String)>);

fn states(content: &Value) -> States {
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

/// Whether this build has them and this system shows them.
pub fn available() -> bool {
    objc2::available!(macos = 14.0) && contents().is_some_and(|contents| contents.join(EXTENSION).exists())
}

/// `Contents` of the bundle this program runs in.
fn contents() -> Option<PathBuf> {
    Some(std::env::current_exe().ok()?.parent()?.parent()?.to_owned())
}

/// What the file says and when the system was told; what is to be done follows from it.
#[derive(Debug, Default)]
struct Book {
    /// Without the time in it. None: there is no file.
    written: Option<Value>,
    written_at: Option<Duration>,
    states: States,
    told_at: Option<Duration>,
    /// The file is newer than what the system was told.
    owes: bool,
}

#[derive(Clone, Debug, Default, PartialEq)]
struct Steps {
    write: bool,
    remove: bool,
    tell: bool,
    /// Look again after this time, when nothing comes before.
    again: Option<Duration>,
}

impl Book {
    fn next(&mut self, now: Duration, content: Option<&Value>) -> Steps {
        let over = |since: Option<Duration>| since.is_none_or(|since| now.saturating_sub(since) >= NOW_AND_THEN);
        let Some(content) = content else {
            let gone = self.written.take().is_some();
            *self = Self {
                told_at: if gone { Some(now) } else { self.told_at },
                ..Self::default()
            };
            return Steps {
                remove: true,
                tell: gone,
                ..Steps::default()
            };
        };
        let mut timeless = content.clone();
        if let Some(fields) = timeless.as_object_mut() {
            fields.remove("at");
        }
        let states = states(content);
        let locked = |content: &Value| content["locked"] == true;
        let urgent = self
            .written
            .as_ref()
            .is_none_or(|before| locked(before) != locked(content) || states != self.states);
        let changed = self.written.as_ref() != Some(&timeless);
        let write = changed || over(self.written_at);
        if write {
            (self.written, self.written_at) = (Some(timeless), Some(now));
        }
        self.states = states;
        self.owes |= changed;
        let tell = self.owes && (urgent || over(self.told_at));
        if tell {
            (self.told_at, self.owes) = (Some(now), false);
        }
        let again = self
            .told_at
            .filter(|_| self.owes)
            .map(|told| (told + NOW_AND_THEN).saturating_sub(now));
        Steps {
            write,
            tell,
            again,
            ..Steps::default()
        }
    }
}

thread_local! {
    static BOOK: RefCell<Book> = RefCell::default();
    static BEGUN: Instant = Instant::now();
}

/// Writes what is shown now and tells the system when it is time. None: nobody is signed in.
pub fn keep(app: &AppHandle, content: Option<Value>, locked: bool) {
    if !available() {
        return;
    }
    let Ok(folder) = app.path().app_data_dir() else { return };
    let content = content.map(|content| if locked { without_names(&content) } else { content });
    let now = BEGUN.with(Instant::elapsed);
    let steps = BOOK.with_borrow_mut(|book| book.next(now, content.as_ref()));
    let file = folder.join(FILE);
    let done = match (&content, steps.write, steps.remove) {
        (Some(content), true, _) => write(&folder, &file, &content.to_string()),
        (_, _, true) => match std::fs::remove_file(&file) {
            Err(error) if error.kind() != std::io::ErrorKind::NotFound => Err(error),
            _ => Ok(()),
        },
        _ => Ok(()),
    };
    if let Err(error) = done {
        eprintln!("the widgets get nothing new: {error}");
        return;
    }
    if steps.tell {
        tell_the_system();
    }
    if let Some(time) = steps.again {
        super::after(app, time, super::again);
    }
}

/// Whole or not at all, and for nobody else on this computer.
fn write(folder: &Path, file: &Path, text: &str) -> std::io::Result<()> {
    std::fs::create_dir_all(folder)?;
    let draft = file.with_extension("json.new");
    // One left over from a crash may be readable for others.
    let _ = std::fs::remove_file(&draft);
    std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&draft)?
        .write_all(text.as_bytes())?;
    std::fs::rename(&draft, file)
}

unsafe extern "C" {
    fn dlopen(path: *const c_char, mode: c_int) -> *mut c_void;
    fn dlsym(library: *mut c_void, name: *const c_char) -> *mut c_void;
}

/// Only the app's own program is heard, and only from Swift: a small library in the bundle does it. Without it
/// this build has no widgets.
fn tell_the_system() {
    const RTLD_NOW: c_int = 2;
    thread_local! {
        static RELOAD: OnceCell<Option<extern "C" fn()>> = const { OnceCell::new() };
    }
    let reload = RELOAD.with(|reload| {
        *reload.get_or_init(|| {
            let path = CString::new(contents()?.join(LIBRARY).as_os_str().as_bytes()).ok()?;
            // SAFETY: a library of our own bundle that stays loaded; the function takes nothing and gives nothing.
            unsafe {
                let library = dlopen(path.as_ptr(), RTLD_NOW);
                if library.is_null() {
                    return None;
                }
                let found = dlsym(library, c"thingprism_widgets_reload".as_ptr());
                (!found.is_null()).then(|| std::mem::transmute::<*mut c_void, extern "C" fn()>(found))
            }
        })
    });
    if let Some(reload) = reload {
        reload();
    }
}

#[cfg(test)]
mod tests {
    use std::os::unix::fs::PermissionsExt;

    use serde_json::json;

    use super::*;

    const MINUTE: Duration = Duration::from_secs(60);

    fn facts(at: u32, left: u32, state: &str) -> Value {
        json!({ "v": 1, "at": at, "accounts": [{ "id": "a", "name": "公司", "left": left, "state": state }] })
    }

    fn did(steps: &Steps) -> (bool, bool) {
        (steps.write, steps.tell)
    }

    #[test]
    fn mere_numbers_wait_for_their_turn() {
        let mut book = Book::default();
        assert_eq!(did(&book.next(MINUTE, Some(&facts(1, 80, "ok")))), (true, true));
        // Only the time is another one.
        assert_eq!(book.next(MINUTE * 2, Some(&facts(2, 80, "ok"))), Steps::default());
        let steps = book.next(MINUTE * 3, Some(&facts(3, 79, "ok")));
        assert_eq!((did(&steps), steps.again), ((true, false), Some(MINUTE * 13)));
        // Nothing new since, but the system does not know the last number yet.
        let steps = book.next(MINUTE * 16, Some(&facts(16, 79, "ok")));
        assert_eq!((did(&steps), steps.again), ((false, true), None));
    }

    #[test]
    fn at_most_four_an_hour_for_numbers_that_never_rest() {
        let mut book = Book::default();
        let told = (0..60 * 24)
            .filter(|n| book.next(MINUTE * *n, Some(&facts(*n, *n, "ok"))).tell)
            .count();
        assert_eq!(told, 96);
    }

    #[test]
    fn what_somebody_waits_for_is_told_at_once() {
        let mut book = Book::default();
        book.next(MINUTE, Some(&facts(1, 80, "ok")));
        assert_eq!(did(&book.next(MINUTE * 2, Some(&facts(2, 0, "out")))), (true, true));
        assert_eq!(did(&book.next(MINUTE * 3, Some(&facts(3, 100, "ok")))), (true, true));
        let locked = without_names(&facts(4, 100, "ok"));
        assert_eq!(did(&book.next(MINUTE * 4, Some(&locked))), (true, true));
        assert_eq!(did(&book.next(MINUTE * 5, Some(&facts(5, 100, "ok")))), (true, true));
        let steps = book.next(MINUTE * 6, None);
        assert!(steps.remove && steps.tell);
        let steps = book.next(MINUTE * 7, None);
        assert!(steps.remove && !steps.tell);
        assert_eq!(did(&book.next(MINUTE * 8, Some(&facts(8, 100, "ok")))), (true, true));
    }

    #[test]
    fn a_file_that_says_the_same_does_not_get_old() {
        let mut book = Book::default();
        book.next(MINUTE, Some(&facts(1, 80, "ok")));
        assert_eq!(did(&book.next(MINUTE * 15, Some(&facts(15, 80, "ok")))), (false, false));
        assert_eq!(did(&book.next(MINUTE * 16, Some(&facts(16, 80, "ok")))), (true, false));
    }

    #[test]
    fn the_file_is_whole_and_for_nobody_else() {
        let folder = std::env::temp_dir().join(format!("thingprism-widgets-{}", std::process::id()));
        let file = folder.join(FILE);
        for text in ["{\"v\":1,\"a\":\"longer\"}", "{\"v\":1}"] {
            write(&folder, &file, text).unwrap();
            assert_eq!(std::fs::read_to_string(&file).unwrap(), text);
            assert_eq!(std::fs::metadata(&file).unwrap().permissions().mode() & 0o777, 0o600);
        }
        assert_eq!(std::fs::read_dir(&folder).unwrap().count(), 1);
        std::fs::remove_dir_all(&folder).unwrap();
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
