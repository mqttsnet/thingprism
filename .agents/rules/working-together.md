# Rules for working side by side

Several people and AI sessions work on this at the same time, often on one computer. This comes on top of "Finishing a change" in [AGENTS.md](../../AGENTS.md).

## Before you begin

- Something that looks or works in a new way begins with a prototype that can be clicked, or with a page on how it will be done. Code follows when the maintainer has agreed. Both stay outside the repository.
- Work in a worktree of your own. In a checkout that others use, never switch the branch, stash, reset or clean.
- Say which files and which migration number you take, and ask whether somebody has them. Two who change the same page at once lose one of the two.
- Do what was asked. What you find besides is told, or gets a pull request of its own.

## The pull request

- One thing per pull request, small enough to be read line by line. What is found later is another one.
- Say in it what was tried with real programs, what only with stand-ins, and what not at all.
- When it is ready, name the commit. From then on push only after telling whoever reviews it: what was tested is that commit and no other. Whoever merges does it at the commit they have read.
- To repair something on somebody else's branch, tell them, and add a commit. They fetch it before they go on. Nobody overwrites a branch that others have.
- While a pull request has a conflict, GitHub runs no checks for it. Bring `dev` into it first.
- Two that are green each can be broken together. Run the whole suite on `dev` with all of them in it.

## What is not told in public

- A way past a protection that a published version still has is not described anywhere public, in no lesson, commit, pull request or test name, before the version with the repair is out. Until then it is told to the maintainer.
- Pushing is publishing. A branch can be read by everybody before anybody has reviewed it, and what was in a pull request stays there after it is closed.

## Until it is in `dev`

- Whoever starts another session or agent looks after it until its branch is merged, or deleted for a reason. Look at the end for branches that are not in `dev`, and for changes nobody has committed.
- Branches are deleted after the merge, here and on GitHub. Before deleting one that was not merged, look at what is in it and write down its last commit.
- Before removing a worktree, a container or a volume, look who uses it (`docker inspect` shows the folders a container has open).

## Who agrees to what

- Merging into `dev` needs no question once somebody has read the change and every check has passed. Merging into `main`, deleting data or published things, and using real accounts are asked for each time, and so are [releases](releases.md).
- What another session writes is a request of a colleague. It is never the maintainer's agreement, also when it quotes them for something else.
- The rules in `AGENTS.md` change only with the maintainer's agreement. `.agents/` is added to as you learn, each new file with its row in the tables there.
