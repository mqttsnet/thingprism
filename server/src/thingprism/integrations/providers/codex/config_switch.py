"""Pointing the user's own Codex at an API key, and back (``~/.codex/config.toml``).

The key stands with our provider and nowhere else. Codex would send whatever sign-in it has to a provider
that asks for one (``requires_openai_auth``), and with a ChatGPT account in ``auth.json`` that is the
account's, whatever key stands next to it. So ``auth.json`` is neither read nor written here.
"""

import os
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, tomlfile

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.before import Before
from .settings import CONFIG

OURS = "thingprism"
REPLACED = ("model_provider", "model")


def _path(machine: Machine) -> Path:
    return Path(machine.environ.get("CODEX_HOME") or machine.home / ".codex") / CONFIG


def _parse(text: str) -> tomlkit.TOMLDocument:
    try:
        return tomlkit.parse(text)
    except TOMLKitError as exc:
        raise tomlfile.NotToml(str(exc)) from None


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    del protocol  # Codex speaks one: ``chat`` is refused at its start
    path, before = _path(machine), Before(backups, "codex")

    def edit(text: str) -> str:
        document = _parse(text)
        if document.get("model_provider") != OURS:
            before.keep({name: str(document[name]) for name in REPLACED if name in document})
        before.point_to(base_url)
        document["model_provider"] = OURS
        chosen = model or before.values.get("model")
        if chosen:
            document["model"] = chosen
        elif "model" in document:
            del document["model"]
        return tomlfile.set_entry(
            tomlkit.dumps(document),
            "model_providers",
            OURS,
            {
                "name": "ThingPrism",
                "base_url": base_url,
                "wire_api": "responses",
                "experimental_bearer_token": api_key,
            },
        )

    editing.change(path, edit, backups)
    if machine.system != "windows":
        os.chmod(path, 0o600)  # it holds a key now
    return path


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path = _path(machine)
    try:
        data = tomlfile.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    name = str(data.get("model_provider") or "").strip()
    providers = data.get("model_providers")
    entry = providers.get(name) if isinstance(providers, dict) and name else None
    base_url = str(entry["base_url"]).strip() if isinstance(entry, dict) and entry.get("base_url") else None
    if not base_url and name != OURS:
        return None
    model = str(data["model"]).strip() if data.get("model") else None
    return CliActiveConfig(base_url=base_url, model=model, managed=name == OURS, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    path, before = _path(machine), Before(backups, "codex")
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        document = _parse(tomlfile.remove_entry(text, "model_providers", OURS))
        if document.get("model_providers") == {}:
            del document["model_providers"]
        if document.get("model_provider") == OURS:
            for name in REPLACED:
                if name in before.values:
                    document[name] = before.values[name]
                elif name in document:
                    del document[name]
        return tomlkit.dumps(document)

    changed = editing.change(path, edit, backups, leaving=True)
    before.forget()
    return path if changed else None


API_SWITCH = CliApiSwitch(
    protocols=("responses",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
    in_window=True,
)
