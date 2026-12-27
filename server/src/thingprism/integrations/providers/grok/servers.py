"""The MCP servers of the user's own ``config.toml``, taken over into that of an account.

The file cannot be linked: it may hold API keys and other services, which come before the sign-in. So only
``[mcp_servers]`` is carried over. What was changed in the account itself stays, and a server that was taken
out of the original goes from the account too, if it came from there.
"""

import json
from pathlib import Path

from thingprism.integrations.toolkit import tomlfile

from ..base import Homes
from ..common.files import fingerprint, read_json, write_atomic, write_json
from ..common.links import OWN

CONFIG = "config.toml"
TABLE = "mcp_servers"
CARRIED = "grok-servers.json"
"""Name and fingerprint of what was carried over last time: entries may hold keys, so not the entries."""


def carry_servers(homes: Homes) -> None:
    if homes.account is None:
        return
    own, kept = homes.account / CONFIG, homes.account / OWN / CARRIED
    before = _text(own)
    try:
        wanted = _servers(_text(homes.original / CONFIG)) if "mcp" in homes.share else {}
        mine = _servers(before)
    except tomlfile.NotToml:
        return  # being written or damaged: leave everything as it is
    last = read_json(kept)
    last = last if isinstance(last, dict) else {}
    text, now = before, {name: _mark(entry) for name, entry in wanted.items()}
    for name in last.keys() - wanted.keys():
        if name in mine and _mark(mine[name]) == last[name]:
            text = tomlfile.remove_entry(text, TABLE, name)
    for name, entry in wanted.items():
        theirs = name in mine and name not in last
        if not theirs and now[name] != last.get(name):
            text = tomlfile.set_entry(text, TABLE, name, entry)
    if text != before:
        write_atomic(own, text.encode(), mode=0o600)
    if now != last:
        kept.parent.mkdir(exist_ok=True, mode=0o700)
        write_json(kept, now)


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as exc:
        raise tomlfile.NotToml(str(path)) from exc


def _servers(text: str) -> dict[str, dict[str, object]]:
    found = tomlfile.loads(text).get(TABLE)
    return {k: v for k, v in found.items() if isinstance(v, dict)} if isinstance(found, dict) else {}


def _mark(entry: dict[str, object]) -> str | None:
    return fingerprint(json.dumps(entry, sort_keys=True, default=str))
