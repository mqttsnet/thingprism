"""``config.toml`` for an account: the user's settings without what would send its sign-in elsewhere.

Codex hands the sign-in it finds to whichever service the settings name. People point their own Codex at
another one, by hand, with a switcher such as CC Switch or with ours, and that must never reach an account
that is signed in to OpenAI. So an account does not work with the user's file itself, as it does with the
rest: it has a copy without those entries, brought up to date before every start. What was changed in the
account's windows goes back into the user's file at the same time, entry by entry, so all accounts keep
the same settings.
"""

import contextlib
import time
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.toolkit import editing, tomlfile

from ..base import Homes
from ..common.files import read_json, write_atomic, write_json
from ..common.links import OWN, is_link, remove_link
from ..common.merged import merge

CONFIG = "config.toml"
STATE = "codex-settings.json"
OWN_SERVICE = "openai"

_ANOTHER_SERVICE = (
    "model_provider",
    "model_providers",
    "openai_base_url",
    "chatgpt_base_url",
    "experimental_realtime_ws_base_url",
    "experimental_realtime_webrtc_call_base_url",
    "oss_provider",
)
_ANOTHER_SIGN_IN = ("forced_login_method", "forced_chatgpt_workspace_id")


def for_accounts(text: str) -> str:
    """The settings as an account may have them. Raises ``NotToml``."""
    document = _parse(text)
    before = tomlkit.dumps(document)
    _clean(document)
    profiles = document.get("profiles")
    if isinstance(profiles, dict):
        for profile in profiles.values():
            if isinstance(profile, dict):
                _clean(profile)
    after = tomlkit.dumps(document)
    return text if after == before else after


def _clean(table: Any) -> None:
    elsewhere = table.get("model_provider", OWN_SERVICE) != OWN_SERVICE
    for name in (*_ANOTHER_SERVICE, *_ANOTHER_SIGN_IN, *(("model",) if elsewhere else ())):
        if name in table:
            del table[name]


def sync(homes: Homes) -> None:
    """Before a start, while nobody works with the account's directory."""
    assert homes.account is not None  # noqa: S101
    own, original = homes.account / CONFIG, homes.original / CONFIG
    if is_link(own):  # as it was up to 0.1.0
        remove_link(own)
    if "settings" not in homes.share:
        return
    try:
        whole = original.read_text(encoding="utf-8-sig") if original.exists() else ""
        clean = for_accounts(whole)
    except (OSError, ValueError):
        return  # being written or damaged: the account goes on with what it had
    state_file = homes.account / OWN / STATE
    now, last, mine = tomlfile.loads(clean), _last(state_file), _mine(own)
    if mine is None or last is None:
        _set_aside(own, now)
        wanted = now
    else:
        wanted = merge(now, mine, last)
    if homes.one_way:  # a model in there was chosen for the service that window had
        users = {"model": now["model"]} if "model" in now else {}
        wanted = {name: value for name, value in wanted.items() if name != "model"} | users
    changed = {name for name in now.keys() | wanted.keys() if now.get(name) != wanted.get(name)}
    back = {name for name in changed if tomlfile.loads(whole).get(name) == now.get(name)}
    back = set[str]() if homes.one_way else back
    if back:
        with contextlib.suppress(editing.EditFailed):  # then they stay in the account alone
            editing.change(original, lambda text: _put(text, wanted, back), homes.account / OWN / "before")
            clean = for_accounts(original.read_text(encoding="utf-8-sig"))
    state_file.parent.mkdir(exist_ok=True, mode=0o700)
    text = _put(clean, wanted, changed)
    if text != (own.read_text(encoding="utf-8-sig") if own.exists() else ""):
        write_atomic(own, text.encode(), mode=0o600)
    write_json(state_file, {"settings": clean}, mode=0o600)


def _last(state_file: Path) -> dict[str, Any] | None:
    state = read_json(state_file)
    text = state.get("settings") if isinstance(state, dict) else None
    try:
        return tomlfile.loads(text) if isinstance(text, str) else None
    except tomlfile.NotToml:
        return None


def _mine(own: Path) -> dict[str, Any] | None:
    """What the account's windows left there, without a service somebody named in them."""
    try:
        return tomlfile.loads(for_accounts(own.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        return None


def _set_aside(own: Path, now: dict[str, Any]) -> None:
    """A file from before there was a copy, or one that cannot be read, is kept but not used."""
    if not own.exists() or _mine(own) == now:
        return
    folder = own.parent / OWN / "aside"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    goal = folder / own.name
    own.replace(goal if not goal.exists() else folder / f"{own.name}.{time.strftime('%Y%m%d-%H%M%S')}")


def _put(text: str, wanted: dict[str, Any], names: set[str]) -> str:
    """``text`` with these entries as wanted. The rest keeps its place and its comments."""
    if not names:
        return text
    document = _parse(text)
    for name in sorted(names):
        if name in wanted:
            document[name] = wanted[name]
        elif name in document:
            del document[name]
    return tomlkit.dumps(document)


def _parse(text: str) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(text)
    except TOMLKitError as exc:
        raise tomlfile.NotToml(str(exc)) from None
