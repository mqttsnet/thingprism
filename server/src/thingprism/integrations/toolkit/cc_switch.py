"""What CC Switch keeps in its database: which MCP servers it looks after, and the services with an API key
that somebody has saved there.

It writes the servers it manages into the tools' files again whenever something changes there, so its
own list wins over ours: here such a server is only switched on and off. Skills show by their links
that they are its own; servers do not, so the names are read from its database. That is a courtesy:
whatever is not as expected means "none".

A service is a row of ``providers``, with the settings of the tool it is for. What those look like is known
in the folder of that tool (``ToolFiles.services``), and for some that are not opened from here in
``cc_switch_others``. A subscription's sign-in is no key and is never taken
along: not one that CC Switch looks after itself, not the ``tokens`` of an ``auth.json``, and not a token that
somebody has put where a key belongs.

The database is only read, and nothing is left beside it. Checked against schema 32 (CC Switch 4.0, MIT,
farion1231/cc-switch: ``database/schema.rs``, ``provider.rs``, ``provider_kind.rs``).
"""

import base64
import binascii
import contextlib
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from thingprism.integrations.llm.shapes import Protocol

from .editing import GATEWAY_KEY

ID = "cc_switch"
MOST = 2000
"""More rows than anybody has."""
LONGEST_KEY = 1000

SIGN_IN = "cc_switch_sign_in"
NO_KEY = "cc_switch_no_key"
OTHER_FORMAT = "cc_switch_other_format"
OTHER_TOOL = "cc_switch_other_tool"
OURS = "cc_switch_ours"

TOKENS = ("sk-ant-oat", "sk-ant-ort", "ghu_", "gho_", "ya29.")
"""How the tokens of sign-ins begin: Claude, GitHub, Google."""
HOSTS_OF_SIGN_INS = ("githubcopilot.com", "chatgpt.com")
"""Services that take no key, only a sign-in."""
STAND_INS = ("$", "{", "!", "PROXY_MANAGED")
"""What stands in the place of a key that is somewhere else."""


class NotAKey(Exception):
    """There is no key to take along. ``code``: one of the reasons above."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class Kept:
    """A service as CC Switch has it for one tool."""

    address: str
    speaks: Protocol
    key: str = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class Services:
    """How CC Switch keeps the services of a tool."""

    apps: tuple[str, ...]
    """Its names for the tool."""
    read: Callable[[Mapping[str, Any], Mapping[str, Any]], Kept]
    """``(settings, meta)`` of a row. Raises ``NotAKey``; without a key it returns an empty one."""


@dataclass(frozen=True, slots=True)
class Service:
    id: str
    """``<app>/<id>``, which is one row of its table."""
    tool: str | None
    """The tool it is for, by our name; ``None``: one that is not opened from here."""
    name: str
    kept: Kept | None
    why: str = ""
    """Without a key: why it stays where it is."""
    own_proxy: bool = False
    """CC Switch reaches it through a proxy of its own."""


def _file(home: Path) -> Path:
    return home / ".cc-switch" / "cc-switch.db"


@contextlib.contextmanager
def _database(path: Path) -> Iterator[sqlite3.Connection]:
    """Read only. The newest changes are in the file beside it, which is there while CC Switch runs. When it
    is not, SQLite would make it, and leave it in somebody else's folder: so it is told that nobody writes,
    which for this moment is true."""
    beside = path.with_name(path.name + "-wal")
    written = beside.is_file() and beside.stat().st_size > 0
    how = "mode=ro" if written else "mode=ro&immutable=1"
    link = sqlite3.connect(f"file:{quote(str(path))}?{how}", uri=True, timeout=1)
    with contextlib.closing(link) as database:
        yield database


def managed_servers(home: Path) -> frozenset[str]:
    path = _file(home)
    if not path.is_file():
        return frozenset()
    names: set[str] = set()
    with contextlib.suppress(sqlite3.Error, OSError), _database(path) as database:
        names = {str(row[0]) for row in database.execute("SELECT id FROM mcp_servers LIMIT 1000")}
    return frozenset(names)


# ------------------------------------------------------------------ services


def services(
    home: Path, tools: Mapping[str, Services], others: Iterable[Services] = ()
) -> list[Service] | None:
    """Everything that is saved there, in its order. ``tools``: by our names; ``others``: of tools that have
    none here. ``None``: there is no CC Switch, or none we can read."""
    path = _file(home)
    if not path.is_file():
        return None
    try:
        with _database(path) as database:
            rows = database.execute(
                "SELECT app_type, id, name, settings_config, category, meta FROM providers "
                "ORDER BY app_type, sort_index, created_at, id LIMIT ?",
                (MOST,),
            ).fetchall()
    except (sqlite3.Error, OSError):
        return None
    known = [*tools.items(), *((None, found) for found in others)]
    apps = {app: (tool, found) for tool, found in known for app in found.apps}
    return [_service(row, apps) for row in rows]


def _service(row: tuple[Any, ...], apps: Mapping[str, tuple[str | None, Services]]) -> Service:
    app, id, name = (str(value or "") for value in row[:3])
    settings, category, meta = _object(row[3]), str(row[4] or ""), _object(row[5])
    tool, reader = apps.get(app, (None, None))
    kept, why = None, ""
    try:
        if _signed_in(meta):
            raise NotAKey(SIGN_IN)
        if reader is None:
            raise NotAKey(OTHER_TOOL)
        kept = _checked(reader.read(settings, meta), official=category == "official")
    except NotAKey as exc:
        why = exc.code
    return Service(f"{app}/{id}", tool, name.strip()[:80], kept, why, bool(text(meta, "proxyUrl")))


def _signed_in(meta: Mapping[str, Any]) -> bool:
    """CC Switch looks after the sign-in of an account for this one."""
    kind, bound = text(meta, "providerType"), text(meta, "authBinding", "source")
    return kind.endswith("_oauth") or kind == "github_copilot" or bound == "managed_account"


def _checked(kept: Kept, *, official: bool) -> Kept:
    key, address = kept.key.strip(), kept.address.strip()
    try:
        host = (urlsplit(address).hostname or "").lower()
    except ValueError:
        host = ""
    if any(host == name or host.endswith(f".{name}") for name in HOSTS_OF_SIGN_INS):
        raise NotAKey(SIGN_IN)
    if not key:
        raise NotAKey(SIGN_IN if official else NO_KEY)
    if key.startswith(TOKENS) or _is_token(key):
        raise NotAKey(SIGN_IN)
    if key.startswith(GATEWAY_KEY):
        raise NotAKey(OURS)
    odd = not key.isascii() or not key.isprintable() or " " in key or len(key) > LONGEST_KEY
    if odd or key.startswith(STAND_INS) or not address:
        raise NotAKey(NO_KEY)
    return Kept(address, kept.speaks, key)


def _is_token(key: str) -> bool:
    """A token of a sign-in that is a JWT names the address of who gave it out. Some services have keys that
    are JWTs as well; those do not."""
    parts = key.split(".")
    if len(parts) != 3 or not key.startswith("eyJ"):
        return False
    try:
        said = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (binascii.Error, ValueError):
        return False
    return text(said, "iss").startswith("https://")


# ------------------------------------------------------------------ for the folders of the tools


def text(value: Any, *path: str) -> str:
    """The text at that place, or nothing."""
    for name in path:
        value = value.get(name) if isinstance(value, Mapping) else None
    return value.strip() if isinstance(value, str) else ""


def protocol(formats: Mapping[str, Protocol], name: str, otherwise: Protocol | None = None) -> Protocol:
    """``formats``: the words that stand for each. Raises ``NotAKey`` for one that nobody here speaks."""
    found = formats.get(name.lower()) if name else otherwise
    if found is None:
        raise NotAKey(OTHER_FORMAT)
    return found


def _object(value: Any) -> dict[str, Any]:
    try:
        found = json.loads(value) if isinstance(value, str) else None
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}
