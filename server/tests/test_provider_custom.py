"""Tools added by a command: what is taken as one, and what must never get through."""

import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from thingprism.integrations.providers.base import Homes, LaunchRequest, LoginMethod, Machine, OpenMode
from thingprism.integrations.providers.common.custom_tool import (
    CommandUnclear,
    CustomTool,
    build,
    check_variable,
    words,
)

ID = uuid.UUID("01a2b7cf-1b5a-744a-8a92-86e64661221f")


@pytest.mark.parametrize(
    ("command", "system", "program", "fixed"),
    [
        ("my-agent", "macos", "my-agent", ()),
        ("my-agent chat --model 'big one'", "linux", "my-agent", ("chat", "--model", "big one")),
        ("'/opt/my tools/agent' run", "macos", "/opt/my tools/agent", ("run",)),
        ("~/bin/agent", "macos", "~/bin/agent", ()),
        (
            r'"C:\Program Files\Agent\agent.exe" chat',
            "windows",
            r"C:\Program Files\Agent\agent.exe",
            ("chat",),
        ),
        (r"C:\tools\agent.exe", "windows", r"C:\tools\agent.exe", ()),
        # Signs of a shell are ordinary letters here, handed to the tool.
        ("agent ; rm -rf ~", "linux", "agent", (";", "rm", "-rf", "~")),
        (
            "agent $(id) `id` | sh && x > out",
            "linux",
            "agent",
            ("$(id)", "`id`", "|", "sh", "&&", "x", ">", "out"),
        ),
    ],
)
def test_a_command_becomes_a_list(command: str, system: str, program: str, fixed: tuple[str, ...]) -> None:
    assert words(command, system) == (program, fixed)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("", "custom_command_unclear"),
        ("   ", "custom_command_unclear"),
        ("'' x", "custom_command_unclear"),
        ("agent 'open", "custom_command_unclear"),
        ("agent\nrm -rf ~", "custom_command_unclear"),
        ("agent\0x", "custom_command_unclear"),
        ("./agent", "custom_not_absolute"),
        ("bin/agent", "custom_not_absolute"),
        ("../agent", "custom_not_absolute"),
    ],
)
def test_what_is_no_command(command: str, code: str) -> None:
    with pytest.raises(CommandUnclear) as caught:
        words(command, "macos")
    assert caught.value.code == code


@pytest.mark.parametrize(
    "name", ["MY_AGENT_HOME", "_x", "AGENT2_DIR", " MY_AGENT_HOME ", "XDG_DATA_HOME", "GOOSE_HOME"]
)
def test_names_that_can_be_used(name: str) -> None:
    assert check_variable(name) == name.strip()


@pytest.mark.parametrize("name", [None, "", "  "])
def test_no_name_is_fine(name: str | None) -> None:
    assert check_variable(name) is None


@pytest.mark.parametrize(
    "name",
    ["PATH", "path", "Path", "LD_PRELOAD", "ld_library_path", "DYLD_INSERT_LIBRARIES", "NODE_OPTIONS",
     "HOME", "SHELL",
     "BASH_ENV", "PYTHONSTARTUP", "PYTHONPATH", "GIT_SSH_COMMAND", "HTTPS_PROXY", "all_proxy",
     "THINGPRISM_DATA_DIR", "PROGRAMFILES", "USERPROFILE", "ELECTRON_RUN_AS_NODE",
     "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS"],
)  # fmt: skip
def test_names_that_change_how_programs_run(name: str) -> None:
    with pytest.raises(CommandUnclear) as caught:
        check_variable(name)
    assert caught.value.code == "custom_variable_taken"


@pytest.mark.parametrize("name", ["1X", "A-B", "A B", "A=B", "A;B", "Ä", "A\nB", "$A"])
def test_what_is_no_name(name: str) -> None:
    with pytest.raises(CommandUnclear) as caught:
        check_variable(name)
    assert caught.value.code == "custom_bad_variable"
    with pytest.raises(ValidationError):
        CustomTool(id=ID, name="x", command="x", home_variable=name)


def test_the_provider_claims_only_what_it_can(tmp_path: Path) -> None:
    tool = CustomTool(id=ID, name="公司助手", command="my-agent chat", home_variable="MY_AGENT_HOME")
    provider = build(tool, "linux")
    assert (
        provider.id == f"custom:{ID.hex}"
        and len(provider.id) <= 40
        and provider.open_modes == (OpenMode.CLI,)
    )
    told = provider.describe()
    can = set(told.supports)
    assert told.login_methods == [LoginMethod.APP] and not provider.tells_identity
    assert not can & {"quota", "conversations", "usage", "resume", "toolkit", "models"}, can
    machine = Machine(system="linux", home=tmp_path, environ={})
    own = Homes(account=tmp_path / "a", original=tmp_path)
    assert provider.isolation is not None and provider.launch is not None
    assert provider.isolation.environment(own, machine) == {"MY_AGENT_HOME": str(tmp_path / "a")}
    assert provider.isolation.environment(Homes(account=None, original=tmp_path), machine) == {}
    plan = provider.launch.plan(
        LaunchRequest(mode=OpenMode.CLI, program=Path("/x"), homes=own, machine=machine, working_dir=tmp_path,
                      env={}, args=("--fast",))
    )  # fmt: skip
    assert plan.args == ("chat", "--fast")
    single = build(CustomTool(id=ID, name="x", command="my-agent"), "linux")
    assert single.isolation is not None and single.isolation.environment(own, machine) == {}
    assert single.describe().login_methods == [LoginMethod.EXISTING]
