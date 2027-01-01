---
name: look-at-a-page
description: Check a change to the web app by eye, in light and dark, on a phone and with things that go wrong. Use it after changing any page, component or style in apps/web, before saying that it is done.
---

# Look at a page

1. **Run it.** `make dev`, or the built app against a server of its own. Never against an installation somebody uses.
2. **Have something to see.** Invented accounts, windows, proxies and the like, with names, e-mail addresses (`…@example.com`) and addresses (`203.0.113.0/24`) that belong to nobody. For each page: a normal one, one that is nearly used up, one that is broken, one that is turned off, a very long name, and none at all. Quotas that were not read for a while are shown faded on purpose, so give them a fresh time.
3. **Look at it** in light, in dark, and at 375 px. The look is kept in `localStorage['thingprism.look']`, for example `{"v":1,"theme":"dark"}`. At 375 px nothing may scroll sideways: `document.documentElement.scrollWidth` is 375.
4. **Use it** with the mouse, and with the keyboard alone: Tab shows where it is, Enter and Escape do what they should. With a finger there is no hovering: everything can still be reached.
5. **Let it go wrong**: a wrong key, a proxy that is down, a server that does not answer. The page says what is wrong and what helps.
6. **Run the browser tests** that use the page (`e2e/tests/`), and `readable`, which checks every page for contrast and for screen readers.

## When the picture is not what it should be

- In a window that is in the background, browsers hold transitions back: bars look empty and pages half faded. Before taking a picture: `document.getAnimations().forEach((a) => a.finish())`. An endless one cannot be finished and throws; catch that.
- Pictures for a pull request contain invented data only. Look for real balances, the ends of keys and names before they leave the computer.
