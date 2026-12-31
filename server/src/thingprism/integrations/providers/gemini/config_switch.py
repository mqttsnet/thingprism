"""Pointing the user's own Gemini CLI at an API key, and back (``~/.gemini``).

The key and the address go into its ``.env``, where its documentation has them. Two of its settings decide
whether they are used (read in google-gemini/gemini-cli, January 2027):

- the way to sign in that was chosen once (``security.auth.selectedType``) wins over every variable. With a
  Google sign-in the address is not looked at, and that sign-in goes to Google as before. So it is set to
  the API key; the sign-in itself is neither read nor touched, and comes back with the old choice.
- it reads only the first ``.env`` it finds on the way up from the project, and most projects have one of
  their own (``advanced.ignoreLocalEnv``).

What stands in the shell wins over the file. There a key of the user's own would be sent to the other
service, or our key to theirs: then nothing is changed, and the user is told.
"""

from pathlib import Path
from typing import Any

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, jsonc

from ..base import CliActiveConfig, CliApiSwitch, Machine, ToolFailed
from ..common.before import Before
from ..common.dotenv_switch import apply_env_block, read_env_block, revert_env_block
from ..reasons import reason
from .isolation import HOME

KEY, ADDRESS, MODEL = "GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL", "GEMINI_MODEL"
OURS: dict[tuple[str, ...], Any] = {
    ("security", "auth", "selectedType"): "gemini-api-key",
    ("advanced", "ignoreLocalEnv"): True,
}


def _folder(machine: Machine) -> Path:
    return Path(machine.environ.get(HOME) or machine.home) / ".gemini"


def _at(text: str, path: tuple[str, ...]) -> Any:
    found: Any = jsonc.loads(text) if text.strip() else {}
    for name in path:
        found = found.get(name) if isinstance(found, dict) else None
    return found


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    del protocol
    for name in (KEY, ADDRESS):
        if machine.environ.get(name):
            raise ToolFailed(reason("tool_switch_shell_first", tool="Gemini CLI", name=name))
    folder, before = _folder(machine), Before(backups, "gemini")
    written = folder / ".env"
    _, managed = read_env_block(written)

    def edit(text: str) -> str:
        if not managed:
            before.keep({})
        for path, value in OURS.items():
            now = _at(text, path)
            if managed and now == value:
                continue
            # Which of the objects around it were not there, so that they can go again.
            missing = next((depth for depth in range(1, len(path)) if _at(text, path[:depth]) is None), 0)
            before.keep(before.values | {".".join(path): {"value": now, "missing": missing}})
            text = jsonc.set_entry(text, path, value)
        before.point_to(base_url)
        return text

    apply_env_block(written, {KEY: api_key, ADDRESS: base_url, MODEL: model or ""}, backups)
    try:
        editing.change(folder / "settings.json", edit, backups)
    except editing.EditFailed:
        if not managed:
            revert_env_block(written, backups)  # half of it would be nobody's wish
        raise
    return written


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path = _folder(machine) / ".env"
    values, managed = read_env_block(path)
    base_url = values.get(ADDRESS) or None
    if not managed and not base_url:
        return None
    return CliActiveConfig(
        base_url=base_url, model=values.get(MODEL) or None, managed=managed, config_path=str(path)
    )


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    folder, before = _folder(machine), Before(backups, "gemini")
    settings = folder / "settings.json"
    if not read_env_block(folder / ".env")[1]:
        return None

    def edit(text: str) -> str:
        for path, value in OURS.items():
            kept = before.values.get(".".join(path))
            if not isinstance(kept, dict) or _at(text, path) != value:
                continue  # somebody has chosen something else since: that is theirs
            if kept.get("value") is not None:
                text = jsonc.set_entry(text, path, kept["value"])
                continue
            text = jsonc.remove_entry(text, path)
            for depth in range(len(path) - 1, max(int(kept.get("missing") or len(path)), 1) - 1, -1):
                if _at(text, path[:depth]) == {}:
                    text = jsonc.remove_entry(text, path[:depth])
        return text

    # First the choice, then the key: in between, a key of ours never goes to Google.
    if settings.is_file():
        editing.change(settings, edit, backups)
    changed = revert_env_block(folder / ".env", backups)
    before.forget()
    return changed


API_SWITCH = CliApiSwitch(
    protocols=("generate",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
