# Rules for vendors and the gateway

Read this before changing `integrations/providers`, `integrations/llm`, `modules/gateway` or `apps/web/src/providers`. That one vendor never affects another is enforced by tests ([AGENTS.md](../../AGENTS.md)). How accounts, sign-ins and the gateway work is in [docs/architecture.md](../../docs/architecture.md).

## What a vendor's folder is based on

- The vendor's own documentation, or the source of its official program. Write where it says so, and from which version, as a comment beside the code. What is only supposed says that it is.
- Only ways of signing in, reading a quota and starting that the vendor describes. Without one there is no quota, and the page says so. An undocumented request can be taken for a question to a model, and then costs something.
- Reading what a vendor or its program writes is tested with anonymized samples. What is not understood counts as not known and never as zero, and it breaks nothing else.
- Official programs change. Before using an option of a newer version, look at the version that is there; for an older one say that it has to be updated, and offer that.

## Keys and sign-ins

- Before settings of the user go into an account's folder, ask what in them could send the sign-in or a key somewhere else, and leave that out (`providers/codex/settings.py`, `providers/claude/profile.py`).
- A key for a window goes into its environment and never into its arguments, which other programs can read. Our address has to win over the settings of the user and of the project folder; where that cannot be made sure, nothing opens.
- Of other people's files and backups only what is surely ours is changed or taken out. A backup can be the last place where their own key still is.
- What a vendor answers can quote the key. It goes through `core/redact.py` before anybody sees it.

## Relays

- An account can lead to a relay, which has the models of everybody and does not support every format for each. Leave out what the vendor itself does not mean for this, not what is unknown.
- Whose model it is, is asked in one place: `maker_of` in `providers/vendors.py`. Names are compared by whole words.

## Blame

- A key is called wrong last. Where the format can be chosen, first try the others, and the other places where a key can stand.
- One failure is no finding. Ask once more before saying that something does not work. What is only slow has not failed.
- Ask a vendor rarely: a balance every half hour at most, through the account's proxy, and only at the vendor's own address.
