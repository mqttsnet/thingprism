"""Pointing the user's own Claude Code at an API key, and back (``env`` in ``~/.claude/settings.json``)."""

from pathlib import Path
from typing import Any

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.before import Before
from . import models
from .profile import CONFIG_DIR, SETTINGS

ADDRESS, TOKEN = "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"
REPLACED = (ADDRESS, TOKEN, *models.ALL)
AT_FIRST = (ADDRESS, TOKEN, models.MODEL)
"""What versions before 0.2.1 changed: they left the other models as they were."""


def _path(machine: Machine) -> Path:
    return Path(machine.environ.get(CONFIG_DIR) or machine.home / ".claude") / SETTINGS


def _env(text: str) -> dict[str, Any]:
    data = jsonc.loads(text) if text.strip() else {}
    env = data.get("env") if isinstance(data, dict) else None
    return env if isinstance(env, dict) else {}


def _put(text: str, name: str, value: Any) -> str:
    where = ("env", name)
    return jsonc.remove_entry(text, where) if value is None else jsonc.set_entry(text, where, value)


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
    small_model: str | None = None,
) -> Path:
    del protocol
    path, before = _path(machine), Before(backups, "claude")

    def edit(text: str) -> str:
        env = _env(text)
        if before.ours(env.get(ADDRESS)):
            kept = {name: value for name, value in before.values.items() if name in REPLACED}
            more = (n for n in REPLACED if n in env and not before.covers(n, at_first=AT_FIRST))
            before.keep_on(kept | {name: env[name] for name in more}, REPLACED)
        else:
            before.keep({name: env[name] for name in REPLACED if name in env}, REPLACED)
        before.point_to(base_url)
        mine = before.values
        chosen = models.variables(model, small_model, frozenset(mine))
        out = _put(_put(text, ADDRESS, base_url), TOKEN, api_key)
        for name in models.ALL:  # what is not said stands as the user had it
            out = _put(out, name, chosen.get(name, mine.get(name)))
        return out

    editing.change(path, edit, backups)
    return path


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    path = _path(machine)
    try:
        env = _env(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    base_url = str(env[ADDRESS]).strip() if env.get(ADDRESS) else None
    model, small = (str(env[n]).strip() if env.get(n) else None for n in (models.MODEL, models.SMALL))
    if not base_url and not model:
        return None
    ours = Before(backups, "claude").ours(env.get(ADDRESS))
    return CliActiveConfig(
        base_url=base_url,
        model=model,
        small_model=small if small != model else None,
        managed=ours,
        config_path=str(path),
    )


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    path, before = _path(machine), Before(backups, "claude")
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        if not before.ours(_env(text).get(ADDRESS)):
            return text  # somebody has set another service since: that is theirs
        for name in REPLACED:
            if before.covers(name, at_first=AT_FIRST):
                text = _put(text, name, before.values.get(name))
        return text

    changed = editing.change(path, edit, backups, leaving=True)
    before.forget()
    return path if changed else None


API_SWITCH = CliApiSwitch(
    protocols=("messages",),
    apply=apply_api_config,
    apply_both=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
    in_window=True,
)
