# Rules for the web app (`apps/web`)

Read this before changing anything in `apps/web`. What is built, and why, is in [docs/architecture.md](../../docs/architecture.md).

## Where things go

- A feature is a folder in `src/features/`. It plugs in without editing anything central, by files that are found by themselves: `routes.ts` (pages), `messages.ts` (texts), `search.ts` (⌘K), `shell.ts` (the frame), `cards.ts` (what it adds to the cards of others). `meta.nav` places a page in the rail, `meta.settings` in the settings menu, `meta.open` outside any workspace. The rail holds only what is used every day.
- What only one AI vendor shows is in `src/providers/<id>/`. Shared code never names a vendor, not even in a comment (`src/providers/registry.test.ts`).
- Controls come from `src/shared/ui/`. Look there before writing one. What a second page needs as well becomes one component there, which takes what differs as props and slots. Pages add to it and never copy it, so a change is made and checked once.
- Server state goes through TanStack Vue Query or the session store. API types are the generated ones (`Schemas['…']`), never written by hand.
- System features (notifications, badge) go through `src/shared/native/`.

## Cards

Everything that is shown as a card is drawn by `src/shared/ui/card/`. A page describes its card (`CardModel`) and writes no styles for it; how cards look is decided only in `card.css` there, for every page at once. `src/shared/ui/card/only.test.ts` fails otherwise.

What a page needs that the card does not have goes in by one of the ways it offers: a block, a component of its own, a slot, or `cards.ts`. Follow [change-a-card](../skills/change-a-card/SKILL.md).

## Look

How everything looks and moves is settled in [look.md](look.md). Read it before writing a style.

- Colours, corners and fonts are defined once: `src/app/theme.ts` and `src/app/styles/`. Components use the `--tp-*` variables, never a colour of their own.
- CSS variables are global. Before inventing `--tp-<name>`, search for it.
- Logos and icons are files in `src/assets/icons/`, one per name, shown through `shared/ui/Icon.vue` and `Flag.vue`. A new logo gets its colour in `src/assets/icons/tints.ts`.
- Gestures follow `src/shared/motion/`.
- Light and dark, the compact density, square corners and a phone (below 760px) all have to look right.

## Texts

[words.md](words.md): which word is used for what, how things are said, and where the texts stand.

## Behaviour

- Nothing is sent, saved or started that nobody pressed for. Looking, testing and saving are separate steps.
- What was found belongs to what was asked: when a field changes, the old answer goes.
- Where the user has not chosen and the default is not known yet, say nothing to the server and let it decide. `null` means "none", which is a choice.

## Tools

Stay on TypeScript 5.9. vue-tsc 3.4 crashes on TypeScript 7, and typescript-eslint 8 supports only TS < 6.1.
