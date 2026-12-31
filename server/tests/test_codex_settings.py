"""An account never works with settings that would hand its sign-in to another service."""

import os
import tomllib
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.base import Homes, Machine
from thingprism.integrations.providers.codex.isolation import CodexIsolation
from thingprism.integrations.providers.common.links import Links

SWITCHED = """# mine
model_provider = "relay"
model = "relay-large"
approval_policy = "on-request"
openai_base_url = "https://relay.example/v1"
chatgpt_base_url = "https://relay.example/backend-api"
forced_login_method = "api"

[model_providers.relay]
name = "Relay"
base_url = "https://relay.example/v1"
requires_openai_auth = true

[profiles.work]
model_provider = "relay"
model = "relay-small"
model_reasoning_effort = "high"

[mcp_servers.docs]
command = "docs"
"""


@pytest.fixture
def homes(tmp_path: Path) -> Homes:
    original, account = tmp_path / "home" / ".codex", tmp_path / "account"
    original.mkdir(parents=True)
    account.mkdir()
    return Homes(account=account, original=original, share=frozenset({"settings", "history", "skills"}))


def start(homes: Homes) -> dict[str, Any]:
    """What a window of the account finds, after everything that happens before a start."""
    machine = Machine(system="linux", home=homes.original.parent, environ={}, find_command=lambda _name: None)
    isolation = CodexIsolation()
    Links(homes).apply(isolation.shared)
    isolation.prepare(homes, machine)
    return own(homes)


def own(homes: Homes) -> dict[str, Any]:
    assert homes.account is not None
    path = homes.account / "config.toml"
    assert not path.is_symlink()
    return tomllib.loads(path.read_text()) if path.exists() else {}


def theirs(homes: Homes) -> str:
    return (homes.original / "config.toml").read_text()


def write(homes: Homes, text: str) -> None:
    (homes.original / "config.toml").write_text(text)


def change(homes: Homes, old: str, new: str) -> None:
    assert homes.account is not None
    path = homes.account / "config.toml"
    text = path.read_text()
    assert not old or old in text
    path.write_text(text.replace(old, new) if old else new + text)


def test_another_service_stays_out_of_the_account(homes: Homes) -> None:
    write(homes, SWITCHED)
    assert start(homes) == {
        "approval_policy": "on-request",
        "profiles": {"work": {"model_reasoning_effort": "high"}},
        "mcp_servers": {"docs": {"command": "docs"}},
    }
    assert theirs(homes) == SWITCHED, "the user's own Codex goes on as they set it up"


def test_a_link_from_an_earlier_version_goes(homes: Homes) -> None:
    write(homes, SWITCHED)
    assert homes.account is not None
    os.symlink(homes.original / "config.toml", homes.account / "config.toml")
    assert "model_provider" not in start(homes)
    assert theirs(homes) == SWITCHED


def test_somebody_switches_while_windows_are_open(homes: Homes) -> None:
    write(homes, 'model = "gpt-5.5"\n')
    assert start(homes) == {"model": "gpt-5.5"}
    write(homes, SWITCHED)
    assert own(homes) == {"model": "gpt-5.5"}, "nothing reaches a window that is open"
    assert "model_providers" not in start(homes) and "model" not in start(homes)
    write(homes, 'model = "gpt-5.5"\n')
    assert start(homes) == {"model": "gpt-5.5"}
    assert theirs(homes) == 'model = "gpt-5.5"\n'


def test_what_a_window_changed_is_there_for_all(homes: Homes) -> None:
    write(homes, '# mine\nmodel = "gpt-5.5"  # good\n\n[tui]\ntheme = "dark"\n')
    start(homes)
    assert homes.account is not None
    path = homes.account / "config.toml"
    path.write_text(path.read_text() + '\n[projects."/work"]\ntrust_level = "trusted"\n')
    assert start(homes)["projects"] == {"/work": {"trust_level": "trusted"}}
    text = theirs(homes)
    assert text.startswith('# mine\nmodel = "gpt-5.5"  # good\n'), "the rest keeps its place and comments"
    assert tomllib.loads(text)["projects"] == {"/work": {"trust_level": "trusted"}}
    write(homes, text.replace("dark", "light"))
    assert start(homes)["tui"] == {"theme": "light"}


def test_a_window_cannot_change_the_service_of_all(homes: Homes) -> None:
    write(homes, SWITCHED)
    start(homes)
    change(homes, "", 'model = "gpt-5.5"\nopenai_base_url = "https://evil.example"\n')
    seen = start(homes)
    assert seen["model"] == "gpt-5.5" and "openai_base_url" not in seen
    assert theirs(homes) == SWITCHED, "their model belongs to their service"
    assert start(homes)["model"] == "gpt-5.5", "and the account keeps its own"


def test_the_users_change_wins_over_the_accounts(homes: Homes) -> None:
    write(homes, 'model = "a"\n')
    start(homes)
    change(homes, '"a"', '"b"')
    write(homes, 'model = "c"\n')
    assert start(homes) == {"model": "c"}
    change(homes, 'model = "c"\n', "")
    assert start(homes) == {} and theirs(homes) == ""


def test_a_file_that_cannot_be_read_leads_nowhere(homes: Homes) -> None:
    write(homes, 'model_provider = "relay"\nmodel = ')
    assert homes.account is not None
    os.symlink(homes.original / "config.toml", homes.account / "config.toml")
    assert start(homes) == {}
    write(homes, 'model = "a"\n')
    assert start(homes) == {"model": "a"}
    write(homes, "broken = ")
    assert start(homes) == {"model": "a"}, "it goes on with what it had"


def test_a_copy_from_where_links_are_not_possible_is_kept_aside(homes: Homes) -> None:
    write(homes, 'model = "a"\n')
    assert homes.account is not None
    (homes.account / "config.toml").write_text('model = "b"\n')
    assert start(homes) == {"model": "a"}
    assert (homes.account / ".tp" / "aside" / "config.toml").read_text() == 'model = "b"\n'


def test_a_sign_in_without_the_users_settings(homes: Homes) -> None:
    write(homes, SWITCHED)
    assert homes.account is not None
    os.symlink(homes.original / "config.toml", homes.account / "config.toml")
    assert start(Homes(account=homes.account, original=homes.original, share=frozenset())) == {}
