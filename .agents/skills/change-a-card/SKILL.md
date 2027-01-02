---
name: change-a-card
description: Show something as a card in the web app, add to a card that is there, or change how all cards look. Use it for any list of things in apps/web that is shown as cards (accounts, windows, pools, proxies, applications, models, computers, skills), and before writing CSS for a box with a border.
---

# Change a card

How it looks and moves is settled in [rules/look.md](../../rules/look.md). One component draws every card: `apps/web/src/shared/ui/card/`. Import from `@/shared/ui/card` only.

## Which way

| You want | Do this | Who is affected |
| --- | --- | --- |
| cards to look different (corners, light, spacing, bars) | change the variables at the top of `card.css`, or its rules | every page |
| another colour for a logo | `src/assets/icons/tints.ts` | wherever the logo is |
| something else on the cards of one page | that page's `use…Card.ts` or `…Cards.vue` | that page |
| one feature to add to the cards of another | `src/features/<yours>/cards.ts` | that kind of card |
| a new way of showing something, for anybody | a new block | whoever uses it |

Never write styles for `.tp-card…` in a page, and never draw a card by hand. `only.test.ts` fails.

## Show something as cards

Turn one of your things into a `CardModel` and give both to the grid. Leave out what there is nothing to say about.

```ts
// src/features/<name>/useThingCard.ts
import { facts, type CardModel } from '@/shared/ui/card'

declare module '@/shared/ui/card/types' {
  interface CardKinds {
    thing: Thing // so that others can add to it
  }
}

export function useThingCard() {
  return (thing: Thing): CardModel => ({
    id: thing.id,
    icon: thing.vendor, // the logo, and with it the colour
    title: thing.name,
    ring: { left: thing.left, label: t('…') }, // percent left; it has to say what of
    blocks: [
      { type: 'meters', items: […] },
      facts(thing.proxy && { icon: 'globe', text: thing.proxy }),
    ],
    state: { tone: 'ok', text: t('…') },
    actions: [{ icon: 'run', label: t('…'), kind: 'main', press: () => start(thing) }],
  })
}
```

```vue
<CardGrid kind="thing" :items="things" :card="card" :current="openId" opens @open="(thing) => …" />
```

- Blocks: `meters`, `figure`, `facts`, `logos`, `shares`, `note`, `words`. Falsy entries are skipped.
- State is one dot and a few words. A reason that is a sentence is a `note`.
- At most one action has words on it (`main`, or `hot` for the one thing to do now); the rest are icons.
- `v-model:selected` with `select-label` lets people select some of them.

## What only this page has

- A component between the other blocks: `{ type: 'custom', component: Calendar, props: { days } }`.
- A piece of template: `{ type: 'slot', name: 'tools' }` and `<template #block-tools="{ item }">`.
- In place of a part of the card: the slots `face`, `badges`, `sub`, `corner`, `state`, `actions`.
- Blocks somewhere that is no card, such as a panel: `<CardBlocks :blocks :name :icon>`.

## Add to the cards of another feature

```ts
// src/features/<yours>/cards.ts, found by itself
export default defineCardExtensions({
  account: () => {
    const today = useTokensToday() // composables can be used here; it runs once per list
    return (card, account) => addTo(card, { facts: [{ icon: 'chart', text: … }] })
  },
})
```

`addTo` takes `badges`, `blocks`, `facts` and `actions`. If it throws, it is left out and the card stays. `features/usage/cards.ts` is an example.

## A new block

1. Its type in `types.ts`, a component in `blocks/`, one line in `blocks/index.ts`, its look in `card.css`.
2. A test in `card.test.ts`: what it shows, and what a screen reader hears.

Only when two pages need it. For one, `custom` is enough.

## Check

`card.test.ts` and `only.test.ts`, then [look at the pages](../look-at-a-page/SKILL.md): all eight kinds when `card.css` changed, as that is the whole point of having one.
