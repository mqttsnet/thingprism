"""Grok Build against a stand-in that behaves as its documentation says: signing in with a code, a directory
for each account, and MCP servers without the keys that stand in the same file."""

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import Homes, Machine, OpenMode
from thingprism.integrations.providers.grok import PROVIDER
from thingprism.integrations.providers.grok.sign_in import CODE
from thingprism.runner.protocol import AccountSpec

from .computer import Computer, wait_until
from .fake_tools import SECRET
from .test_provider_sign_in import Attempt

TOOL = "grok"
OWN_CONFIG = """# mine
[model.other]
api_key = "canary"
[endpoints]
models_base_url = "https://elsewhere.test"
[mcp_servers.one]
command = "npx"
args = ["a"]
"""


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    made.tools.install("grok")
    yield made
    made.close()


def config(computer: Computer, account: AccountSpec) -> Path:
    home = computer.homes(account).account
    assert home is not None
    return home / "config.toml"


def servers(computer: Computer, account: AccountSpec) -> dict[str, object]:
    """After getting ready for a start."""
    computer.call(account)
    path = config(computer, account)
    return tomllib.loads(path.read_text()).get("mcp_servers", {}) if path.exists() else {}


# ------------------------------------------------------------------ signing in


@pytest.mark.parametrize("code_in_link", [False, True])
def test_with_a_code(computer: Computer, code_in_link: bool) -> None:
    computer.tools.set(code_in_link=code_in_link)
    account = computer.account(TOOL)
    attempt = Attempt(computer, account, "device_code")
    wait_until(lambda: attempt.now.user_code and attempt.now.url)
    assert (attempt.now.user_code, attempt.now.state) == ("K7QD-M2XP", "waiting_code")
    assert attempt.link().startswith("https://auth.x.ai/device"), "and not the page with help"
    computer.tools.set(consent=True)
    done = attempt.end()
    assert done.state == "done" and done.identity is not None and done.identity.email is None
    kept = [p.model_dump_json() for p in attempt.seen] + attempt.run.output
    assert SECRET not in "\n".join(kept) and computer.opened == []
    assert not (computer.home / ".grok" / "auth.json").exists(), "the user's own sign-in is another one"


def test_saying_no_on_the_page(computer: Computer) -> None:
    computer.tools.set(declined=True)
    done = Attempt(computer, computer.account(TOOL), "device_code").end()
    assert done.state == "failed" and done.reason is not None and done.reason.code == "sign_in_declined"


def test_what_is_a_code() -> None:
    texts = ("Code: AB12-CD34", "x?user_code=AB12-CD34&a=1", "v1-AB12-CD34", "GROK-4", "ABCDE-12345")
    found = [CODE.search(t) for t in texts]
    assert [m.group(1) if m else None for m in found] == ["AB12-CD34", "AB12-CD34", None, None, "ABCDE-12345"]


def test_the_way_that_opens_a_browser_past_the_proxy_is_not_offered() -> None:
    assert "browser" not in PROVIDER.descriptor.login_methods and PROVIDER.keeps_to_proxy


# ------------------------------------------------------------------ an account's own directory


def test_every_account_has_a_directory_of_its_own(computer: Computer) -> None:
    accounts = [computer.account(TOOL), computer.account(TOOL)]
    computer.sign_in(accounts[0], "")
    isolation = PROVIDER.isolation
    assert isolation is not None
    assert isolation.identity(computer.call(accounts[0])) is not None
    assert isolation.identity(computer.call(accounts[1])) is None
    computer.environ |= {
        name: "canary" for name in ("XAI_API_KEY", "GROK_CONFIG", "GROK_AUTH_PROVIDER_COMMAND")
    }
    computer.environ["GROK_SCROLL_LINES"] = "3"
    call = computer.call(accounts[1])
    assert call.env["GROK_HOME"] == str(computer.homes(accounts[1]).account)
    assert "canary" not in call.env.values() and call.env["GROK_SCROLL_LINES"] == "3"


def test_the_users_own_choice_of_a_directory_is_kept(tmp_path: Path) -> None:
    isolation = PROVIDER.isolation
    assert isolation is not None
    machine = Machine(system="linux", home=tmp_path, environ={"GROK_HOME": "/data/grok"})
    original = isolation.original(machine)
    assert original == Path("/data/grok")
    assert isolation.environment(Homes(account=None, original=original), machine) == {
        "GROK_HOME": "/data/grok"
    }


# ------------------------------------------------------------------ MCP servers


@pytest.fixture
def original(computer: Computer) -> Path:
    path = computer.home / ".grok" / "config.toml"
    path.parent.mkdir()
    path.write_text(OWN_CONFIG)
    return path


def test_an_account_gets_the_servers_and_not_the_keys_beside_them(computer: Computer, original: Path) -> None:
    account = computer.account(TOOL)
    assert servers(computer, account) == {"one": {"command": "npx", "args": ["a"]}}
    path = config(computer, account)
    assert "canary" not in path.read_text() and "elsewhere" not in path.read_text()
    assert path.stat().st_mode & 0o077 == 0 and original.read_text() == OWN_CONFIG


def test_what_was_changed_in_the_account_stays(computer: Computer, original: Path) -> None:
    account = computer.account(TOOL)
    servers(computer, account)
    path = config(computer, account)
    path.write_text(
        'theme = "x"\n[mcp_servers.one]\ncommand = "mine"\n[mcp_servers.own]\nurl = "https://a.test"\n'
    )
    assert servers(computer, account) == {"one": {"command": "mine"}, "own": {"url": "https://a.test"}}
    original.write_text('[mcp_servers.own]\nurl = "https://b.test"\n[mcp_servers.two]\ncommand = "uvx"\n')
    assert servers(computer, account) == {
        "one": {"command": "mine"}, "own": {"url": "https://a.test"}, "two": {"command": "uvx"},
    }  # fmt: skip
    assert path.read_text().startswith('theme = "x"\n')


def test_a_server_that_is_gone_goes_from_the_account_too(computer: Computer, original: Path) -> None:
    account = computer.account(TOOL)
    servers(computer, account)
    original.write_text("[mcp_servers\n")
    assert servers(computer, account).keys() == {"one"}, "a damaged file says nothing"
    original.write_text("")
    assert servers(computer, account) == {}


# ------------------------------------------------------------------ starting


def test_it_starts_with_a_key_only_where_the_account_is_one(computer: Computer) -> None:
    for number, key in enumerate(("xai-of-the-account", None)):
        account = computer.account(TOOL, api_key=key)
        if key is None:
            computer.sign_in(account, "")
        computer.supervisor.start(computer.spec(account))
        wait_until(lambda n=number: len(computer.tools.started) > n)
        assert computer.tools.started[number]["key"] == key
        assert computer.tools.started[number]["argv"] == []


def test_the_app_is_shown_and_not_offered() -> None:
    shown = PROVIDER.describe()
    why = shown.unproven[OpenMode.DESKTOP]
    assert shown.open_modes == [OpenMode.CLI] and why.code == "grok_desktop_unproven" and "Cursor" in why.text
    assert not {"resume", "models", "quota"} & set(shown.supports), "no documented way to what is left"
    assert {"usage", "move"} <= set(shown.supports)
