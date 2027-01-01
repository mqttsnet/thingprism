"""Telling apart who is signed in, by the keys of ``Identity``.

A key is ``<person>``, or ``<person>.<workspace>`` at a vendor where one person may be in several workspaces,
each with a quota of its own. Not every version of a tool says which workspace it is, so a key may lack it:
then it is not known, which is different from another one. Nobody is told that somebody else has signed in
because a tool was updated, or went back a version.
"""

from collections.abc import Collection, Iterable

from .files import fingerprint

SEPARATOR = "."
WORKSPACE_LENGTH = 16


def workspace_of(vendor_id: str | None) -> str | None:
    """The second part of a key, from the id the vendor has given the workspace."""
    found = fingerprint(vendor_id)
    return found[:WORKSPACE_LENGTH] if found else None


def with_workspace(person: str | None, workspace: str | None) -> str | None:
    return f"{person}{SEPARATOR}{workspace}" if person and workspace else person


def parts(key: str | None) -> tuple[str, str]:
    """(person, workspace). Empty: not known."""
    person, _, workspace = (key or "").partition(SEPARATOR)
    return person, workspace


def same(one: str | None, other: str | None, crowded: Collection[str] = ()) -> bool:
    """Whether the two are one account, as far as anybody can tell. A key without its workspace counts as the
    same person's other one, except where that person has several (``crowded``): it could be any of them."""
    if not one or not other:
        return False
    if one == other:
        return True
    (person, here), (whose, there) = parts(one), parts(other)
    return person == whose and not (here and there) and person not in crowded


def elsewhere(one: str | None, other: str | None) -> bool:
    """The same person in two workspaces."""
    (person, here), (whose, there) = parts(one), parts(other)
    return bool(person and here and there) and person == whose and here != there


def fuller(new: str | None, before: str | None) -> str | None:
    """What to remember after ``new`` was read: it, unless it only lacks the workspace that is known."""
    if new and before and new != before and same(new, before) and not parts(new)[1]:
        return before
    return new or before


def crowded(keys: Iterable[str | None]) -> frozenset[str]:
    """The people that several workspaces are known of."""
    seen: dict[str, set[str]] = {}
    for key in keys:
        person, workspace = parts(key)
        if workspace:
            seen.setdefault(person, set()).add(workspace)
    return frozenset(person for person, workspaces in seen.items() if len(workspaces) > 1)
