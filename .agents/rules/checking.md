# Rules for checking a change

- A change is checked the way somebody would use it, not only by its tests: open the page, press the button, read what it says. Then the cases that go wrong: nothing there, a wrong key, no network, a small window.
- A fault that was found gets a test that fails without the repair. Run it once without.
- Try it as somebody else as well: a member, somebody who may only look, somebody who was just removed, two people in the same moment. What has to do with rights, keys and proxies is tried by another person or agent who wants to get past it.
- A failure that does not come back is not settled. Find the reason before running it again ([find-why-a-test-sometimes-fails](../skills/find-why-a-test-sometimes-fails/SKILL.md)).
- Tests never use a real account, a real AI service or the developer's own `~/.codex`, `~/.claude` and the like. `server/tests/fake_tools` has stand-ins for the official programs, `e2e/stand-ins` for the services.
- `make check` before pushing, and `make test-pg` when tables or several rows are touched. Pull requests into `dev` run the server, web and contract checks and build the image, **not the browser tests**: after changing a page, run those that use it (`E2E_ARGS="accounts readable" e2e/run.sh <image> personal`).
- Two checkouts can run at the same time: give containers, volumes and ports names of your own (`E2E_STACK`, `SMOKE_PORT`), and remove what you have started, and nothing else.
- Say what was not checked. "Should work" is not checked.
