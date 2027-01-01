# Rules for releases

Read [docs/release-maintenance.md](../../docs/release-maintenance.md) first: it has the steps, the checks and the rules for migrations. This is what else was agreed.

- **Every release needs a word of its own from the maintainer.** That something may be merged, or that the last version was released, is no such word. Finished changes wait in `dev`.
- Ask before something new in kind is published for the first time, for example another sort of installer. It cannot be taken back.
- A published version is never replaced. What is wrong in it is repaired in the next one.
- When a release is made from `dev`, nothing else is merged into `dev` from the moment it is cut until it is in `main`. Otherwise it comes along, or its migrations are missing in `released.txt`. Run `python3 scripts/released_migrations.py --all` on the exact commit that is released.
- A small release that must not bring everything from `dev` is made on a branch from `main`, with only the commits it is for and the repairs of tests they need. Afterwards `main` goes back into `dev`. Keep branches that may go into one free of other work, and do not merge `dev` into them.
- A migration counts as released as soon as a build with it has run on data that somebody wants to keep, not only when it stands in `released.txt`.
- Upgrades are supported and tried from 0.1.0 on. Pages, documents and notes do not speak of what was before.
- GitHub shows the README of `main`, so people see a change to it only with the release. Look before each one that it says what can be downloaded then.
- A change to the pipeline is rehearsed on its branch, without `publish`. A rehearsal counts for the commit it ran on, and not for what was pushed later.
- After publishing, look at it as a user gets it: pull the image, start it on an empty volume, go through the first setup, restart. Then the digest goes into `scripts/upgrade-from.txt`, and `deploy/docker/hub-overview.md` is brought up to date.
