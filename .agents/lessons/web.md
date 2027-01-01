# Lessons: the web app

- **A variable that two things use.** The notices read `--tp-card-shadow` as something of their own; when the cards defined it for the whole page, the notices had the cards' shadow. CSS variables are global: search for a name before using it.
- **A slot that looks filled.** `<Field><Button v-if="changed" /></Field>` passes a slot even while `changed` is false, so `$slots.default` is true and the field makes room for nothing, or shows its fallback. Put the condition on the slot: `<template v-if="changed" #default>`.
- **Parts of words.** The cheapest model was looked for with `includes('lite')`, which is in "abliterated", and `'mini'` is in every Gemini. Names are compared by whole words.
- **A name in a comment.** A test looks for the names of vendors in shared code and finds them in comments too, when they stand in quotes.
- **A default that only the server knew.** The form said "direct" while the workspace had a default proxy, and sent `null`, which means "none". What is not known yet is not sent.
- **Two clicks in one moment.** A script that ticks two boxes in the same tick gets only the second: the first has not come back from the parent yet. People cannot do that; test with one click after the other.
