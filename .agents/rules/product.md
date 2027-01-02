# Rules for the product

Read this before adding or changing something people see or can do. What is built is in [docs/architecture.md](../../docs/architecture.md), what must never happen in [AGENTS.md](../../AGENTS.md).

## Who it is for

- People who have several AI accounts, not people who know how such things work. A feature is done when somebody who has never seen it gets to the first result without help. Walk it that way, from an empty installation, and repair what one stumbles over.
- The law and the terms of the vendors come before every feature. What they do not allow is not built, and not hidden behind a switch either.

## What belongs in

- What is kept has an entry and a page. What has no place is deleted together with its code: no hidden entry, nothing kept for later. The one exception is what still has to be tried with the real program (`DesktopProgram.unproven`); it is shown greyed out, with the reason.
- All vendors have the same pages and features, and each says what it can do. Something for one vendor only is agreed with the maintainer first.
- An account is added once, in 账号. Everywhere else it is only used. It offers 工作 or 对话 only where it is really signed in to that. Lists are grouped by vendor, not by tool.
- Little on a page: what is needed now, and the rest one press away. No sentence the page can do without. Places in the navigation have an icon and a word.
- What can be known is filled in and can be changed: a vendor's own address, the time zone and language of the exit. Ask only for what nobody else can know.
- A list to choose from shows what one chooses by. For a proxy that is the country, whether it works, and how fast. What cannot be used, such as a pool nobody is in, says so and is never preselected.

## Who decides

- What cannot be undone happens only when its owner presses and confirms. Pools, notifications, timers, the gateway and MCP never lead there, and a test shows it (`test_everything_that_leads_to_using_a_reset`).
- The server asks no model anything by itself, not even to see whether an account answers again: it costs tokens. Where reading a quota could cost something, it is read only when somebody presses 刷新 (`providers/kimi_code/quota.py`).
- Pressing a notification, a row in the tray or a card opens what it is about. Only the button that says so does something.
- What waits for an answer can be put aside, and stays in the bell until it is settled.

## What is said is true

- What is not known is shown as not known: no zero, no "full", no estimate. A number says from when it is, and a vendor's number is shown as the vendor gives it.
- Something is done when whoever did it has said so, for example the other computer. Until then the page says what it waits for.
- What many use is looked at once. Proxies are checked in `modules/proxies`, and whatever shows or needs the result reads it from there. A hundred accounts behind one proxy are one check, not a hundred.
