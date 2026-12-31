"""One-click API gateway config switching, inspection and revert for DeepSeek Harness (``~/.dsh/.env``)."""

from pathlib import Path

from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol

from ..base import CliActiveConfig, CliApiSwitch, Machine
from ..common.dotenv_switch import apply_env_block, read_env_block, revert_env_block


def _path(machine: Machine) -> Path:
    return Path(machine.environ.get("DSH_HOME") or machine.home / ".dsh") / ".env"


def apply_api_config(
    machine: Machine,
    protocol: GatewayProtocol,
    base_url: str,
    api_key: str,
    model: str | None,
    backups: Path,
) -> Path:
    """Atomically upsert our managed ``# thingprism`` block in ``~/.dsh/.env`` after a backup."""
    values = {"DEEPSEEK_API_KEY": api_key, "DEEPSEEK_BASE_URL": base_url}
    if model:
        values["DEEPSEEK_MODEL"] = model
    return apply_env_block(_path(machine), values, backups)


def inspect_api_config(machine: Machine) -> CliActiveConfig | None:
    """Read non-secret endpoint/model info from ``~/.dsh/.env``."""
    path = _path(machine)
    values, managed = read_env_block(path)
    base_url = values.get("DEEPSEEK_BASE_URL") or None
    model = values.get("DEEPSEEK_MODEL") or None
    if not managed and not base_url and not model:
        return None
    return CliActiveConfig(base_url=base_url, model=model, managed=managed, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    """Remove only our managed block from ``~/.dsh/.env``."""
    return revert_env_block(_path(machine), backups)


API_SWITCH = CliApiSwitch(
    protocols=("chat", "messages"),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
