"""One-click API gateway config switching, inspection and revert for Gemini CLI (``~/.gemini/.env``)."""

from pathlib import Path

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.dotenv_switch import apply_env_block, read_env_block, revert_env_block


def _path(machine: Machine) -> Path:
    base = machine.environ.get("GEMINI_CLI_HOME")
    return (Path(base) / ".gemini" / ".env") if base else (machine.home / ".gemini" / ".env")


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically upsert our managed ``# thingprism`` block in ``~/.gemini/.env`` after a backup."""
    values = {"GEMINI_API_KEY": api_key, "GOOGLE_GEMINI_BASE_URL": base_url}
    if model:
        values["GEMINI_MODEL"] = model
    return apply_env_block(_path(machine), values, backups)


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret endpoint/model info from ``~/.gemini/.env``."""
    path = _path(machine)
    values, managed = read_env_block(path)
    base_url = values.get("GOOGLE_GEMINI_BASE_URL") or None
    model = values.get("GEMINI_MODEL") or None
    if not managed and not base_url and not model:
        return None
    return CliActiveConfig(base_url=base_url, model=model, managed=managed, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove only our managed block from ``~/.gemini/.env``."""
    return revert_env_block(_path(machine), backups)


API_SWITCH = CliApiSwitch(
    protocols=("chat",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
