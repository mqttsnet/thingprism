# Rules for how the app looks and moves

This look is settled. Follow it for everything new, and improve it in the one place where each part is defined, so that every page changes together. The reference is the system widgets and settings of Apple's platforms: calm surfaces, big clear numbers, colour that means something, motion that can be interrupted.

## The idea

- A thing is recognised before it is read: **its logo first, in a ring of what is left, with a faint light of its colour from that corner.** Everything else on the card is ink on a calm surface.
- **Numbers are the content.** What people look for (what is left, a balance, a latency) is large, in the rounded figures, with its unit small and grey behind it.
- One thing to do stands out. The rest are icons that are quiet until somebody comes near.
- Nothing is there to decorate. A light, a line or a movement that says nothing goes.

## Colour

| What | Colour | Where it is defined |
| --- | --- | --- |
| The one action of a page | coral, `--tp-primary` | `src/app/theme.ts` |
| Where you are, what is on, focus | cyan, `--tp-secondary`, `--tp-focus` | `theme.ts` |
| Whose it is | the colour of the logo, `tintOf()` | `src/assets/icons/tints.ts` |
| Fine, little left, nothing left | green, amber, red: `--tp-success-fill`, `--tp-warning-fill`, `--tp-error-fill` | `theme.ts`; when it begins: `src/shared/ui/levels.ts` |
| Words about those | the darker `--tp-success`, `--tp-warning`, `--tp-error` | `theme.ts` |

- **State goes before brand.** A bar is in the colour of its logo while there is enough. Below 20% it is amber and at nothing red, whoever's it is. Use `levelOf` and `levelColor`, never a number of your own.
- Brand colour is for surfaces and shapes, at 17% in light and 30% in dark, never for sentences. A logo's colour is moved by `tintOf` until it can be seen in both themes.
- A dot, a ring, a bar and the edge of one card never disagree.
- Colour is never the only sign: there is a word beside it. Words keep a contrast of 4.5.
- Out of use is grey, not transparent: pictures fade to half, words turn to `--tp-text-muted` and can still be read.

## Surfaces

- Cards lie on the panel: corners of 16 px, an edge of one pixel at 8.5% of the text colour, a wide soft shadow. In dark the edge is light and there is hardly a shadow.
- What lies inside has corners that run along those outside: the outer ones less the distance between them.
- No lines where space is enough. One hairline separates what a card says from what can be done.
- Sizes and strengths are the variables at the top of `shared/ui/card/card.css`.

## Bars and rings

- Every bar that says how much is left is `shared/ui/Meter.vue`, and looks as `shared/ui/bar.css` says: round ends, the part that is gone in the same colour but faint, a little lighter at its beginning. On a card it is 7 px high, in tables 5.
- A thin line across it shows where it would be, were it used evenly.
- Under it stands when it is full again, counted down: days and hours, then hours and minutes, and seconds in the last hour.
- Not known is hatched, neither empty nor full. An old reading is faded.
- A ring always says in words what it is that is left.

## Type

- The system's own fonts. Figures in `--tp-round` with `tabular-nums`, so that they stand still while they change.
- Large is tight (`-0.02em` from 24 px on), small is not. Weight says what matters, before size does.
- A title has one line and is cut off at its end, with the whole of it as a tooltip. Names of things are never cut in the middle.

## Motion

| What | How |
| --- | --- |
| Anything that opens, moves or grows | `--tp-spring`, 0.49 s: no overshoot, and it can be turned round at any moment |
| Bars and rings | grow from nothing when they come, in 0.9 s, and later go from where they are |
| A card under the pointer | rises by 2 px, its light gets half again as strong, its edge takes a little of its colour |
| A press | answers within 0.06 s: cards to 98.5%, buttons to 96.5% |
| Something that is in use right now | a glint runs along its bars every 2.6 s, and its dot breathes |
| Something that was thrown | `--tp-fling`, the only one that overshoots |

- Movement says that something happens: it grows, it is in use, it was pressed. What only waits stands still.
- At most the things in use move by themselves. Never the whole page, and nothing in the corner of somebody's eye.
- Everything works without motion: `prefers-reduced-motion` and 设置 → 外观 switch it off for all (`src/app/styles/motion.css`). Use CSS transitions and animations, so that this rule reaches them.
- Only `transform`, `opacity` and the width of a bar are animated.

## Before you add something of your own

1. Is there a part for it in `src/shared/ui/`? Use it.
2. Does the part lack something? Add it there, for everybody.
3. Is it a new kind of thing? Look at how a card does it, and take its colours, corners and timing. Then write it down here.
