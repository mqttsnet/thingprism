"""One set of settings kept in two places: the user's own file and the copy an account works with."""

from collections.abc import Mapping
from typing import Any


def merge(
    original: Mapping[str, Any], mine: Mapping[str, Any], last: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Per entry: the original's value, unless only the account's changed since the last time."""
    if last is None:
        return dict(original)
    merged = dict(original)
    for name, value in mine.items():
        if value != last.get(name) and original.get(name) == last.get(name):
            merged[name] = value
    for name in last:
        if name not in mine and original.get(name) == last[name]:
            merged.pop(name, None)
    return merged
