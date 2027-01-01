# Lessons: the web app

- **A variable that two things use.** The notices read `--tp-card-shadow` as something of their own; when the cards defined it for the whole page, the notices had the cards' shadow. CSS variables are global: search for a name before using it.
- **A slot that looks filled.** `<Field><Button v-if="changed" /></Field>` passes a slot even while `changed` is false, so `$slots.default` is true and the field makes room for nothing, or shows its fallback. Put the condition on the slot: `<template v-if="changed" #default>`.
- **Parts of words.** The cheapest model was looked for with `includes('lite')`, which is in "abliterated", and `'mini'` is in every Gemini. Names are compared by whole words.
- **A name in a comment.** A test looks for the names of vendors in shared code and finds them in comments too, when they stand in quotes.
- **A default that only the server knew.** The form said "direct" while the workspace had a default proxy, and sent `null`, which means "none". What is not known yet is not sent.
- **Two clicks in one moment.** A script that ticks two boxes in the same tick gets only the second: the first has not come back from the parent yet. People cannot do that; test with one click after the other.
- **Only in the built page.** `translate` beside `transform` in one rule, and `backdrop-filter` beside its `-webkit-` name: the build keeps one of the two. The line at the bottom stood half outside of a phone, while the development server showed it right. Write one property, and look at the built page (`pnpm build`, or the image) after changing how something is placed.
- **Lost on the way into the shared component.** When the pages took over the common card, the pools lost the number that said how much is left. When a page moves to a shared component, put the old and the new one side by side, for every state, and go through what each one tells.
- **A press that was only meant to look.** Pressing the notification that asks whether to change to another account changed it. Opening and doing are two things, also in the tray.
- **The first in the list.** A dialog chose the first pool by itself, and that one was empty, so whoever only pressed on got something that could not work. Preselect what works, or nothing.
- **A list from before the repair.** Something seemed to be still wrong after it was repaired, because the test setup had kept the old list. Read it anew before changing the code again.
