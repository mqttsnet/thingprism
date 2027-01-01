"""Adding an API key to the user's own Kimi Code as a provider of ours, and taking it out again.

Two programs are called ``kimi``: Kimi Code (``~/.kimi-code``) and its predecessor (``~/.kimi``), which
is no longer maintained. Both read a ``config.toml`` with providers and models, but name OpenAI's format
differently.
"""

import os
from pathlib import Path

import tomlkit
from tomlkit.exceptions import TOMLKitError

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.toolkit import editing, tomlfile

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.before import Before
from .isolation import FORMER_HOME, HOME

OURS = "thingprism"
CONTEXT = 200_000
"""Kimi Code wants to know how much a model can read. The API key does not tell; this is what the usual
models have at least."""


def _place(machine: Machine) -> tuple[Path, bool]:
    """The file, and whether it is the predecessor's: only where nothing of Kimi Code is there."""
    now = Path(machine.environ.get(HOME) or machine.home / ".kimi-code")
    former = Path(machine.environ.get(FORMER_HOME) or machine.home / ".kimi")
    old = not now.exists() and former.exists()
    return (former if old else now) / "config.toml", old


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
    assert model is not None  # noqa: S101 - ``needs_model``
    (path, old), before = _place(machine), Before(backups, "kimi_code")
    kind = "anthropic" if protocol == "messages" else "openai_legacy" if old else "openai"

    def edit(text: str) -> str:
        document = _parse(text)
        if document.get("default_model") != OURS:
            before.keep({"model": str(document["default_model"])} if "default_model" in document else {})
        before.point_to(base_url)
        document["default_model"] = OURS
        out = tomlfile.set_entry(
            tomlkit.dumps(document),
            "providers",
            OURS,
            {"type": kind, "base_url": base_url, "api_key": api_key},
        )
        return tomlfile.set_entry(
            out, "models", OURS, {"provider": OURS, "model": model, "max_context_size": CONTEXT}
        )

    editing.change(path, edit, backups)
    if machine.system != "windows":
        os.chmod(path, 0o600)
    return path


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path, _ = _place(machine)
    try:
        data = tomlfile.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    providers, models = data.get("providers"), data.get("models")
    entry = providers.get(OURS) if isinstance(providers, dict) else None
    if not isinstance(entry, dict):
        return None
    named = models.get(OURS) if isinstance(models, dict) else None
    return CliActiveConfig(
        base_url=str(entry["base_url"]).strip() if entry.get("base_url") else None,
        model=str(named["model"]).strip() if isinstance(named, dict) and named.get("model") else None,
        managed=True,
        config_path=str(path),
    )


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    (path, _), before = _place(machine), Before(backups, "kimi_code")
    if not path.is_file():
        return None

    def edit(text: str) -> str:
        out = tomlfile.remove_entry(tomlfile.remove_entry(text, "providers", OURS), "models", OURS)
        document = _parse(out)
        for table in ("providers", "models"):
            if document.get(table) == {}:
                del document[table]
        if document.get("default_model") == OURS:
            if "model" in before.values:
                document["default_model"] = before.values["model"]
            else:
                del document["default_model"]
        return tomlkit.dumps(document)

    changed = editing.change(path, edit, backups, leaving=True)
    before.forget()
    return path if changed else None


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
    needs_model=True,
)
