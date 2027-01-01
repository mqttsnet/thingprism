# Lessons: tests

Most failures that came and went were faults of the test, and some were real. Each was understood by making it happen every time, not by running it again: [find-why-a-test-sometimes-fails](../skills/find-why-a-test-sometimes-fails/SKILL.md).

- **The server does things by itself.** It asks computers what was used a few seconds after the start, asks services for their models, and looks after windows all the time. Tests that expected "one command", "the same number of queries" or "nothing for five seconds" failed on a slow machine. Look only for the kind of command you mean, answer that one whatever comes first, and leave out what the background does.
- **Time as proof.** "After a tenth of a second nothing came", "after six seconds the page has moved on". A machine that pauses for a moment is enough. Wait for what shows it, with plenty of time, and let a stand-in go on when it is told to.
- **The whole clock was moved.** To begin another round a test set the time forward. The computer then counted as gone and was not asked. Move only the moment of the thing you test.
- **`_` stands for any letter.** `LIKE 'conversation_%'` also found the command `conversations`. Use `startswith(…, autoescape=True)`.
- **A change that changed nothing.** A test put an `x` at the end of a sealed message, to see that it is refused. Every 256th time it was an `x` already. Change what is there.
- **A rule that looked at nothing.** After an update of FastAPI `app.routes` held only routers, and two rules about all routes agreed with everything. A test that walks through things says how many it expects at least, as `_routes` in `test_architecture.py` does.
- **Green on SQLite.** The first upgrade on PostgreSQL failed, and only SQLite had been tried. Types, locks and NUL in texts differ. `make test-pg` for whatever touches tables or several rows.
- **An empty database upgrades always.** What goes wrong hangs on what people have: accounts of an earlier version, settings, windows that are open. `scripts/upgrade.sh` fills the old version first. Something new that people keep is added to `scripts/upgrade_check.py`.
- **The other machine has more, or less.** GitHub's has Chrome, and a test that wanted a computer without it opened a real window. `no_real_browser` in `conftest.py` stops that now. Debian's own Node is older than ours. Say in a test what the computer has, and do not take it from the one it runs on.
- **Each part was green.** The tests of a new feature passed. Only the walk over every route, with everything together, found buttons that ended in an internal error. Run the whole suite before handing over, and once more on what was merged.
- **Two installations, one database.** Settings copied for "another computer" still had the address of the first database, so a test of restoring wrote over the one that was open. Where a test plays two computers, check that they are two.
