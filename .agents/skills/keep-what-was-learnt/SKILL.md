---
name: keep-what-was-learnt
description: Write down a rule, a way of doing something or a lesson, so that the next person or AI tool knows it. Use it when the user says that something should always be done in a certain way, when a mistake was made that could happen again, or when .agents/ or AGENTS.md is changed.
---

# Keep what was learnt

## Where

Take the first that fits:

1. **A test**, if a machine can check it. Then one line in the rules that names the test.
2. **`AGENTS.md`**, if breaking it once does harm that cannot be undone (data, secrets, releases), or if everybody needs it every time. It is read at the start of every task, so each line there costs something.
3. **`.agents/rules/<area>.md`**, if it always holds for one area.
4. **`.agents/skills/<name>/SKILL.md`**, if it is a way to do something, step by step.
5. **`.agents/lessons/<area>.md`**, if it went wrong once and might again.

What is built and why belongs into `docs/architecture.md`. Plans, research and notes about other products do not belong into the repository at all.

## How

- Search first. If it is there already, sharpen that line instead of adding a second one. Two places that say different things are worse than none.
- Say what to do, in which file, and why in half a sentence. Without the reason nobody knows when it no longer holds.
- Take out what is no longer true in the same change.
- **A rule** is one bullet.
- **A lesson** has three parts: what happened, why, and what to do. When it happens a second time it becomes a test or a rule and leaves the lessons.
- **A skill** is a folder with `SKILL.md`. `name` is the folder's name; `description` says what it is for and when to use it, as a tool decides by it alone. Keep it under 150 lines. Then:
  - `ln -s ../../.agents/skills/<name> .claude/skills/<name>`, for Claude Code;
  - a line in the table of `AGENTS.md`.

## Who reads it first

- What you learnt goes into the same pull request as the code it comes from, and is merged only after somebody else has read it.
- Not sure whether it may be public? Do not write it down, and do not push it. Ask the maintainer first.

## Never

The repository is public: no names, e-mail addresses, accounts, keys, paths of somebody's computer, prices or plans. Write "the maintainer's computer", not whose. `server/tests/test_agents_folder.py` looks for the obvious ones; read it yourself for the others.

Nor a way past a protection that a published version still has: see [What is not told in public](../../rules/working-together.md#what-is-not-told-in-public).
