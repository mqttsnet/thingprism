"""``.claude.json`` and ``settings.json``: the two files that cannot simply be linked.

``.claude.json`` holds both who is signed in and the MCP servers, so only the servers are carried
over from the original one. ``settings.json`` is linked unless it sends Claude Code to another
service or key (tools that switch third-party services write that into it); linked, it would make
every account ignore its own sign-in, so then the account gets a copy without those entries. What
Claude Code itself changed in the copy is kept.

The merge and the lock are adapted from CC Switch (MIT, farion1231/cc-switch,
``services/claude_account/{shared,cc_lock}.rs``).
"""

import contextlib
import fnmatch
import os
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from ..base import Homes, Machine, Shared
from ..common.files import read_json, write_json
from ..common.links import OWN, Links, is_link, remove_link

PROFILE = ".claude.json"
SETTINGS = "settings.json"
MIRROR = "claude-mirror.json"
CONFIG_DIR = "CLAUDE_CONFIG_DIR"

OTHER_SERVICE = ("ANTHROPIC_*", "CLAUDE_CODE_USE_*", "CLAUDE_CODE_OAUTH_*", "CLAUDE_*CONFIG_DIR")
"""Variables that send Claude Code to another sign-in, key or service."""
OTHER_SERVICE_SETTINGS = frozenset(
    {
        "apiKeyHelper",
        "awsAuthRefresh",
        "awsCredentialExport",
        "forceLoginMethod",
        "forceLoginOrgUUID",
        "model",
    }
)
FIRST_START = ("hasCompletedOnboarding", "theme")
"""Preferences a new account takes over, so it does not go through the introduction again."""
LOCK_STALE_SECONDS = 10.0
LOCK_WAIT_SECONDS = 3.0


def original_profile(original: Path, machine: Machine) -> Path:
    """Next to the home directory, unless the user chose another configuration directory."""
    return original / PROFILE if machine.environ.get(CONFIG_DIR) else machine.home / PROFILE


def profile_of(homes: Homes, machine: Machine) -> Path:
    return homes.account / PROFILE if homes.account else original_profile(homes.original, machine)


def points_elsewhere(name: str) -> bool:
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in OTHER_SERVICE)


def sync(homes: Homes, machine: Machine) -> None:
    """Bring an account's two files up to date before a start."""
    if homes.account is None:
        return
    state_file = homes.account / OWN / MIRROR
    state = read_json(state_file)
    state = state if isinstance(state, dict) else {}
    before = repr(state)
    _settings(homes, state)
    _profile(homes, machine, state)
    if repr(state) != before:
        state_file.parent.mkdir(exist_ok=True, mode=0o700)
        write_json(state_file, state)


# ------------------------------------------------------------------ settings.json


def without_other_service(settings: Mapping[str, Any]) -> dict[str, Any]:
    kept = {k: v for k, v in settings.items() if k not in OTHER_SERVICE_SETTINGS}
    env = kept.get("env")
    if isinstance(env, dict):
        kept["env"] = {k: v for k, v in env.items() if not points_elsewhere(k)}
        if not kept["env"]:
            del kept["env"]
    return kept


def _settings(homes: Homes, state: dict[str, Any]) -> None:
    assert homes.account is not None  # noqa: S101
    own, original = homes.account / SETTINGS, homes.original / SETTINGS
    if "settings" not in homes.share:
        if is_link(own):
            remove_link(own)
        state.pop("settings", None)
        return
    wanted = read_json(original)
    if original.exists() and not isinstance(wanted, dict):
        return  # being written or damaged: leave everything as it is
    wanted = wanted or {}
    clean = without_other_service(wanted)
    if clean == wanted or wanted.keys() - clean.keys() == {"model"}:
        state.pop("settings", None)
        # A copy from when the original had such entries is set aside if it differs.
        Links(homes).apply([Shared(name=SETTINGS, group="settings", kind="file")])
        return
    if is_link(own):
        remove_link(own)
    mine = read_json(own)
    mine = mine if isinstance(mine, dict) else {}
    last = state.get("settings")
    merged = _merge(clean, mine, last if isinstance(last, dict) else None)
    if merged != mine:
        write_json(own, merged, mode=0o600)
    state["settings"] = clean


def _merge(original: dict[str, Any], mine: dict[str, Any], last: dict[str, Any] | None) -> dict[str, Any]:
    """Per entry: the original's value, unless only the account's changed since the last time."""
    if last is None:
        return original
    merged = dict(original)
    for name, value in mine.items():
        if value != last.get(name) and original.get(name) == last.get(name):
            merged[name] = value
    for name in last:
        if name not in mine and original.get(name) == last[name]:
            merged.pop(name, None)
    return merged


# ------------------------------------------------------------------ .claude.json


def _profile(homes: Homes, machine: Machine, state: dict[str, Any]) -> None:
    assert homes.account is not None  # noqa: S101
    path = homes.account / PROFILE
    source = read_json(original_profile(homes.original, machine))
    source = source if isinstance(source, dict) else {}
    servers = source.get("mcpServers")
    servers = servers if isinstance(servers, dict) and "mcp" in homes.share else {}
    mirrored: list[str] = state.get("mcp") or []
    with _locked(path):
        current = read_json(path)
        if path.exists() and not isinstance(current, dict):
            return
        current = current or {}
        profile = dict(current)
        mine = profile.get("mcpServers")
        mine = dict(mine) if isinstance(mine, dict) else {}
        # Only what came from the original is taken away again; the account's own servers stay.
        for name in mirrored:
            if name not in servers:
                mine.pop(name, None)
        mine.update(servers)
        if mine or "mcpServers" in profile:
            profile["mcpServers"] = mine
        for name in FIRST_START:
            if name not in profile and name in source:
                profile[name] = source[name]
        if profile != current:
            write_json(path, profile, mode=0o600)
    state["mcp"] = sorted(servers)


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """The lock Claude Code takes for this file: a folder beside it, abandoned when it gets old.

    When it cannot be had in time the file is written anyway; the write replaces it as a whole."""
    lock = path.with_name(path.name + ".lock")
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    held = False
    while not held and time.monotonic() < deadline:
        try:
            os.mkdir(lock)
            held = True
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > LOCK_STALE_SECONDS:
                    os.rmdir(lock)
                    continue
            time.sleep(0.05)
        except OSError:
            break
    try:
        yield
    finally:
        if held:
            with contextlib.suppress(OSError):
                os.rmdir(lock)
