"""Changing one entry of a TOML file. ``tomlkit`` keeps comments, order and spacing of the rest."""

import tomllib
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AbstractTable, InlineTable


class NotToml(ValueError):
    """The file is not what it should be; it is left as it is."""


def loads(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise NotToml(str(exc)) from None


def set_entry(text: str, table: str, name: str, entry: dict[str, Any]) -> str:
    """The text with ``[table.name]`` as given. What stands there already keeps its place, and its
    comments stay with the lines that do not change."""
    document = _parse(text)
    if table not in document:
        document.add(table, tomlkit.table(is_super_table=True))
    servers = document[table]
    if not isinstance(servers, AbstractTable | dict):
        raise NotToml(f"{table} is not a table")
    found = servers.get(name)
    if isinstance(found, AbstractTable | dict):
        for key in [key for key in found if key not in entry]:
            del found[key]
        for key, value in entry.items():
            if key not in found or found[key] != value:
                found[key] = value
    elif isinstance(servers, InlineTable):
        servers[name] = entry  # all on one line, as the user began it
    else:
        fresh = tomlkit.table()
        for key, value in entry.items():
            fresh.add(key, value)
        servers[name] = fresh
    return tomlkit.dumps(document)


def remove_entry(text: str, table: str, name: str) -> str:
    document = _parse(text)
    servers = document.get(table)
    if not isinstance(servers, AbstractTable | dict) or name not in servers:
        return text
    del servers[name]
    return tomlkit.dumps(document)


def _parse(text: str) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(text)
    except TOMLKitError as exc:
        raise NotToml(str(exc)) from None
