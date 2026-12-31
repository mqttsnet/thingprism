"""Pointing the user's own DeepSeek Harness at an API key, and back (``~/.dsh/.env``).

It speaks Anthropic's format only, and the model is chosen in the program."""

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
    del protocol, model
    return apply_env_block(
        _path(machine), {"DEEPSEEK_API_KEY": api_key, "DEEPSEEK_BASE_URL": base_url}, backups
    )


def inspect_api_config(machine: Machine, backups: Path) -> CliActiveConfig | None:
    del backups
    path = _path(machine)
    values, managed = read_env_block(path)
    base_url = values.get("DEEPSEEK_BASE_URL") or None
    if not managed and not base_url:
        return None
    return CliActiveConfig(base_url=base_url, managed=managed, config_path=str(path))


def revert_api_config(machine: Machine, backups: Path) -> Path | None:
    return revert_env_block(_path(machine), backups)


API_SWITCH = CliApiSwitch(
    protocols=("messages",),
    apply=apply_api_config,
    inspect=inspect_api_config,
    revert=revert_api_config,
)
