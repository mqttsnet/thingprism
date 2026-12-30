"""Skills, MCP servers and rules in a temporary home directory, as the user's computer runs them."""

import base64
import json
import os
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import device, skills
from thingprism.integrations.toolkit.base import EntryShape, JsonServers, McpFile, ToolFiles
from thingprism.integrations.toolkit.editing import EditFailed
from thingprism.integrations.toolkit.mcp_paste import read_paste
from thingprism.integrations.toolkit.places import Places
from thingprism.integrations.toolkit.probe import probe
from thingprism.integrations.toolkit.servers import Server

from .proxy_fakes import site

SECRET = "canary-secret-value"
FAKE = str(Path(__file__).with_name("fake_mcp.py"))


class Tool:
    def __init__(self, id: str, toolkit: ToolFiles) -> None:
        self.id = id
        self.toolkit = toolkit


ALPHA = Tool(
    "alpha",
    ToolFiles(
        home=".alpha",
        mcp=McpFile(path=".alpha.json", format=JsonServers(), entry=EntryShape(typed=True)),
        skills=".alpha/skills",
        rules=".alpha/AGENTS.md",
    ),
)
"""Has no switch for a server, and takes links."""
BETA = Tool(
    "beta",
    ToolFiles(
        home=".beta",
        mcp=McpFile(
            path=".beta/mcp.json",
            format=JsonServers(),
            entry=EntryShape(url="serverUrl", urls=("url",), takes_sse=False, off=("disabled", True)),
        ),
        skills=".beta/skills",
        shared_skills=(".agents/skills", ".alpha/skills"),
        copies_skills=True,
        rules=".beta/AGENTS.md",
    ),
)
"""Has a switch, wants copies, and reads other tools' skills as well."""
TOOLS = [ALPHA, BETA]

DOCS = {
    "type": "stdio",
    "command": "npx",
    "args": ["-y", "docs-mcp"],
    "env": {"TOKEN": SECRET},
    "timeout": 30,
}


@pytest.fixture
def home(tmp_path: Path) -> Path:
    for tool in TOOLS:
        (tmp_path / tool.toolkit.home).mkdir()
    (tmp_path / ".alpha.json").write_text(
        json.dumps({"account": {"id": 1}, "mcpServers": {"docs": DOCS}, "z": [1, 2]}, indent=4)
    )
    return tmp_path


def _skill(folder: Path, name: str, text: str = "Body", **files: str) -> Path:
    place = folder / name
    place.mkdir(parents=True)
    head = (
        f"---\nname: {name} title\ndescription: >-\n  Does things\n  well\nmetadata:\n  version: 1.2\n---\n"
    )
    (place / "SKILL.md").write_text(f"{head}{text}\n")
    for path, content in files.items():
        (place / path.replace("__", ".")).write_text(content)
    return place


def _apply(home: Path, *changes: dict[str, Any]) -> dict[str, Any]:
    out = device.apply(home, TOOLS, {"changes": list(changes)})
    json.dumps(out)  # it travels as JSON
    return out


def _switch(kind: str, name: str, provider: str, enabled: bool, **more: Any) -> dict[str, Any]:
    return {"op": "switch", "kind": kind, "name": name, "provider": provider, "enabled": enabled, **more}


def _on(state: dict[str, Any], kind: str) -> set[tuple[str, str]]:
    return {(e["name"], e["provider"]) for e in state[kind] if e["enabled"]}


def _alpha(home: Path) -> dict[str, Any]:
    return json.loads((home / ".alpha.json").read_text())


# ------------------------------------------------------------------ MCP servers


def test_a_scan_changes_nothing_and_leaves_secrets_where_they_are(home: Path) -> None:
    before = {p: p.read_bytes() for p in home.rglob("*") if p.is_file()}
    state = device.scan(home, TOOLS, {})
    (docs,) = state["mcp"]
    assert (docs["name"], docs["provider"], docs["enabled"], docs["variant"]) == ("docs", "alpha", True, 0)
    assert docs["server"]["secrets"] == ["env.TOKEN"] and SECRET not in json.dumps(state)
    assert {p: p.read_bytes() for p in home.rglob("*") if p.is_file()} == before
    complete = device.scan(home, TOOLS, {"with_secrets": True})["mcp"][0]["complete"]
    assert complete["env"] == {"TOKEN": SECRET}
    sources = {s["id"]: s for s in state["sources"]}
    assert sources["alpha"] == {"id": "alpha", "path": "~/.alpha", "present": True, "count": 1}
    assert not sources["cc_switch"]["present"]


def test_switching_off_and_on_brings_everything_back(home: Path) -> None:
    before = _alpha(home)
    out = _apply(home, _switch("mcp", "docs", "alpha", False))
    assert out["results"] == [{"ok": True, "reason": None}] and _on(out["state"], "mcp") == set()
    assert "docs" not in _alpha(home)["mcpServers"] and _alpha(home)["account"] == {"id": 1}
    (parked,) = out["state"]["mcp"]
    assert not parked["enabled"] and parked["server"]["command"] == "npx"
    kept = home / ".thingprism" / "mcp.json"
    assert SECRET in kept.read_text() and kept.stat().st_mode & 0o077 == 0
    _apply(home, _switch("mcp", "docs", "alpha", True))
    assert _alpha(home) == before  # the time limit and the key as well
    assert SECRET not in kept.read_text()


def test_another_tool_gets_it_in_its_own_words(home: Path) -> None:
    out = _apply(home, _switch("mcp", "docs", "beta", True))
    beta = json.loads((home / ".beta/mcp.json").read_text())
    # The key is copied on the computer; what only the first tool knows stays there.
    assert beta == {
        "mcpServers": {"docs": {"command": "npx", "args": ["-y", "docs-mcp"], "env": {"TOKEN": SECRET}}}
    }
    assert _on(out["state"], "mcp") == {("docs", "alpha"), ("docs", "beta")} and SECRET not in json.dumps(out)
    _apply(home, _switch("mcp", "docs", "beta", False))
    assert json.loads((home / ".beta/mcp.json").read_text())["mcpServers"]["docs"]["disabled"] is True
    out = _apply(home, _switch("mcp", "docs", "beta", True))
    assert "disabled" not in json.loads((home / ".beta/mcp.json").read_text())["mcpServers"]["docs"]


def test_a_new_server_from_the_page(home: Path) -> None:
    remote = {"transport": "http", "url": "https://mcp.example/x", "headers": {"Authorization": SECRET}}
    both = [_switch("mcp", "web", id, True, server=remote) for id in ("alpha", "beta")]
    _apply(home, *both)
    assert _alpha(home)["mcpServers"]["web"] == {
        "type": "http",
        "url": "https://mcp.example/x",
        "headers": {"Authorization": SECRET},
    }
    assert json.loads((home / ".beta/mcp.json").read_text())["mcpServers"]["web"]["serverUrl"]
    old = {"transport": "sse", "url": "https://mcp.example/sse"}
    out = _apply(
        home,
        _switch("mcp", "old", "beta", True, server=old),
        _switch("mcp", "old", "alpha", True, server=old),
        _switch("mcp", "bad", "alpha", True, server={"transport": "http", "url": "nonsense"}),
        _switch("mcp", "bad name!", "alpha", True, server=remote),
        _switch("mcp", "nowhere", "alpha", True),
        _switch("mcp", "web", "gamma", True),
    )
    codes = [r["reason"]["code"] if r["reason"] else None for r in out["results"]]
    assert codes == [
        "toolkit_no_sse",
        None,
        "toolkit_bad_address",
        "toolkit_bad_name",
        "toolkit_not_found",
        "toolkit_not_supported",
    ]


def test_differences_are_seen_and_can_be_settled(home: Path) -> None:
    other = {
        "mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp@2"], "env": {"TOKEN": SECRET}, "own": 1}
        }
    }
    (home / ".beta/mcp.json").write_text(json.dumps(other))
    variants = {e["provider"]: e["variant"] for e in device.scan(home, TOOLS, {})["mcp"]}
    assert set(variants.values()) == {0, 1}
    # A key that differs is a difference too, although nobody outside sees it.
    other["mcpServers"]["docs"] |= {"args": ["-y", "docs-mcp"], "env": {"TOKEN": "other"}}
    (home / ".beta/mcp.json").write_text(json.dumps(other))
    assert {e["variant"] for e in device.scan(home, TOOLS, {})["mcp"]} == {0, 1}
    out = _apply(home, {"op": "unify", "name": "docs", "from": "alpha"})
    assert {e["variant"] for e in out["state"]["mcp"]} == {0}
    beta = json.loads((home / ".beta/mcp.json").read_text())["mcpServers"]["docs"]
    assert beta["env"] == {"TOKEN": SECRET} and beta["own"] == 1


def test_a_broken_file_is_reported_and_left_alone(home: Path) -> None:
    (home / ".beta/mcp.json").write_text('{"mcpServers": {')
    state = device.scan(home, TOOLS, {})
    assert [(p["provider"], p["reason"]["code"]) for p in state["problems"]] == [
        ("beta", "toolkit_file_unreadable")
    ]
    assert _on(state, "mcp") == {("docs", "alpha")}
    out = _apply(home, _switch("mcp", "docs", "beta", True), _switch("mcp", "docs", "alpha", False))
    assert [r["ok"] for r in out["results"]] == [False, True]
    assert (home / ".beta/mcp.json").read_text() == '{"mcpServers": {'


def test_a_tool_that_was_never_used_gets_no_files(home: Path) -> None:
    (home / ".beta").rmdir()
    out = _apply(home, _switch("mcp", "docs", "beta", True), _switch("skill", "x", "beta", True))
    assert {r["reason"]["code"] for r in out["results"]} == {"toolkit_tool_missing"}
    assert not (home / ".beta").exists()


def test_removing_takes_it_from_every_tool(home: Path) -> None:
    _apply(home, _switch("mcp", "docs", "beta", True), _switch("mcp", "docs", "alpha", False))
    out = _apply(home, {"op": "remove", "kind": "mcp", "name": "docs"})
    assert out["state"]["mcp"] == [] and SECRET not in (home / ".thingprism/mcp.json").read_text()
    backups = "".join(p.read_text() for p in (home / ".thingprism/backups").rglob("*") if p.is_file())
    assert SECRET in backups  # it can still be brought back by hand


# ------------------------------------------------------------------ skills


def test_skills_are_linked_or_copied_and_one_copy_is_ours(home: Path) -> None:
    files = {"SKILL.md": b"---\nname: Review\n---\nLook.", "run.sh": b"echo", "docs/a.md": b"a"}
    install = {
        "op": "install",
        "name": "review",
        "files": {k: base64.b64encode(v).decode() for k, v in files.items()},
    }
    out = _apply(home, install, _switch("skill", "review", "alpha", True))
    ours = home / ".thingprism/skills/review"
    assert (home / ".alpha/skills/review").resolve() == ours.resolve() and (ours / "docs/a.md").is_file()
    found = {(s["name"], s["provider"]): s for s in out["state"]["skills"]}
    mine = found[("review", "alpha")]
    assert mine["source"] == "own" and mine["title"] == "Review" and mine["script_files"] == ["run.sh"]
    # The second tool reads the first one's folder, so it has the skill without being asked.
    assert found[("review", "beta")]["fixed"] and found[("review", "beta")]["source"] == "own"

    _apply(home, _switch("skill", "review", "beta", True))
    copy = home / ".beta/skills/review"
    assert copy.is_dir() and not copy.is_symlink() and (copy / "SKILL.md").read_bytes() == files["SKILL.md"]
    install["files"]["SKILL.md"] = base64.b64encode(b"---\nname: Review 2\n---\n").decode()  # type: ignore[index]
    out = _apply(home, install)
    assert {s["title"] for s in out["state"]["skills"]} == {"Review 2"}  # the copy is new as well
    _apply(home, _switch("skill", "review", "beta", False), _switch("skill", "review", "alpha", False))
    assert not copy.exists() and not (home / ".alpha/skills/review").exists() and ours.is_dir()
    out = _apply(home, {"op": "remove", "kind": "skill", "name": "review"})
    assert out["state"]["skills"] == [] and list((home / ".thingprism/backups/skills").iterdir())


def test_a_tools_own_skill_is_moved_and_never_deleted(home: Path) -> None:
    own = _skill(home / ".alpha/skills", "notes", helper__py="print(1)")
    before = skills.digest(own)
    out = _apply(home, _switch("skill", "notes", "alpha", False))
    (kept,) = out["state"]["skills"]
    assert (kept["provider"], kept["enabled"], kept["description"]) == (None, False, "Does things well")
    assert kept["version"] == "1.2" and kept["script_files"] == ["helper.py"]
    assert skills.digest(home / ".thingprism/skills/notes") == before and not own.exists()
    _apply(home, _switch("skill", "notes", "alpha", True))
    assert own.is_symlink() and skills.digest(own) == before


def test_a_skill_of_one_tool_can_be_given_to_another(home: Path) -> None:
    own = _skill(home / ".alpha/skills", "notes")
    before = skills.digest(own)
    (home / ".beta/skills").mkdir()
    beta = Tool("beta", ToolFiles(home=".beta", skills=".beta/skills"))
    changes = {"changes": [_switch("skill", "notes", "beta", True)]}
    out = device.apply(home, [ALPHA, beta], changes)
    assert out["results"][0]["ok"] and _on(out["state"], "skills") == {("notes", "alpha"), ("notes", "beta")}
    ours = home / ".thingprism/skills/notes"
    assert own.is_symlink() and own.resolve() == ours.resolve() and skills.digest(ours) == before
    assert (home / ".beta/skills/notes").resolve() == ours.resolve()
    # The other way round the first tool wants copies, so it keeps one.
    _skill(home / ".beta/skills", "copied")
    _apply(home, _switch("skill", "copied", "alpha", True))
    assert not (home / ".beta/skills/copied").is_symlink() and (home / ".alpha/skills/copied").is_symlink()


def test_what_cc_switch_manages_is_only_linked_and_unlinked(home: Path) -> None:
    theirs = _skill(home / ".cc-switch/skills", "polish")
    (home / ".alpha/skills").mkdir()
    (home / ".alpha/skills/polish").symlink_to(theirs)
    import shutil

    shutil.copytree(theirs, home / ".beta/skills/polish")  # it copies for tools that want copies
    state = device.scan(home, TOOLS, {})
    assert {(s["provider"], s["source"], s["managed_by"]) for s in state["skills"]} == {
        ("alpha", "cc_switch", "cc_switch"),
        ("beta", "cc_switch", "cc_switch"),
    }
    out = _apply(
        home,
        _switch("skill", "polish", "alpha", False),
        _switch("skill", "polish", "beta", False),
        {"op": "remove", "kind": "skill", "name": "polish"},
    )
    assert all(r["ok"] for r in out["results"]) and (theirs / "SKILL.md").is_file()
    (listed,) = out["state"]["skills"]
    assert (listed["enabled"], listed["managed_by"]) == (False, "cc_switch")
    _apply(home, _switch("skill", "polish", "alpha", True))
    assert (home / ".alpha/skills/polish").resolve() == theirs.resolve()


def test_shared_and_taken_names(home: Path) -> None:
    _skill(home / ".agents/skills", "common")
    out = _apply(home, _switch("skill", "common", "beta", False))
    assert out["results"][0]["reason"]["code"] == "toolkit_shared_skill"
    (common,) = out["state"]["skills"]
    assert common["fixed"] and common["source"] == "shared" and common["provider"] == "beta"
    _skill(home / ".alpha/skills", "same", "theirs")
    _skill(home / ".thingprism/skills", "same", "ours")
    taken = _apply(home, _switch("skill", "same", "alpha", True), _switch("skill", "no", "alpha", True))
    assert [r["reason"]["code"] for r in taken["results"]] == ["toolkit_name_taken", "toolkit_not_found"]
    assert "theirs" in (home / ".alpha/skills/same/SKILL.md").read_text()
    # A link that leads nowhere is replaced.
    (home / ".alpha/skills/gone").symlink_to(home / "nowhere")
    _skill(home / ".thingprism/skills", "gone")
    assert _apply(home, _switch("skill", "gone", "alpha", True))["results"][0]["ok"]


@pytest.mark.parametrize(
    ("name", "files", "code"),
    [
        ("../x", {"SKILL.md": ""}, "toolkit_bad_name"),
        (".x", {"SKILL.md": ""}, "toolkit_bad_name"),
        ("x", {"README.md": ""}, "toolkit_skill_unreadable"),
        ("x", {"SKILL.md": "", "../evil": ""}, "toolkit_unsafe_package"),
        ("x", {"SKILL.md": "", "/etc/evil": ""}, "toolkit_unsafe_package"),
        ("x", {"SKILL.md": "", "C:evil": ""}, "toolkit_unsafe_package"),
        ("x", {"SKILL.md": "", "a\\..\\evil": ""}, "toolkit_unsafe_package"),
    ],
)
def test_a_package_cannot_leave_its_folder(home: Path, name: str, files: dict[str, str], code: str) -> None:
    out = _apply(home, {"op": "install", "name": name, "files": files})
    assert out["results"][0]["reason"]["code"] == code
    assert not [p for p in home.parent.rglob("evil*")] and not list((home / ".thingprism/skills").glob("*"))


def test_a_package_has_a_limit(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(skills, "MAX_FILES", 2)
    with pytest.raises(EditFailed) as caught:
        skills.install(Places(home), "x", {"SKILL.md": b"", "a": b"", "b": b""})
    assert caught.value.code == "toolkit_skill_too_big"


# ------------------------------------------------------------------ rules


def test_rules_go_into_the_tools_own_file(home: Path) -> None:
    (home / ".alpha/AGENTS.md").write_text("Mine\n")
    rule = {"op": "rule", "id": "0192f0c1-0000", "name": "R", "text": "Speak Chinese"}
    out = _apply(home, *({**rule, "provider": id, "enabled": True} for id in ("alpha", "beta")))
    assert {(r["id"], r["provider"]) for r in out["state"]["rules"]} == {
        ("0192f0c1-0000", "alpha"),
        ("0192f0c1-0000", "beta"),
    }
    out = _apply(home, {**rule, "provider": "alpha", "enabled": False})
    assert (home / ".alpha/AGENTS.md").read_text() == "Mine\n"
    out = _apply(home, {"op": "remove", "kind": "rule", "id": "0192f0c1-0000"}, {"op": "dance"})
    assert out["state"]["rules"] == [] and out["results"][1]["reason"]["code"] == "toolkit_not_supported"


# ------------------------------------------------------------------ trying a server


def _python(mode: str = "", **env: str) -> Server:
    return Server(transport="stdio", command=sys.executable, args=(FAKE, mode), env=env)


@pytest.mark.parametrize("mode", ["", "greets"])
def test_a_server_tells_what_it_can_do(mode: str) -> None:
    found = probe(_python(mode, NAME="Notes"))
    assert found.problem is None and [t.name for t in found.tools] == ["read", "write"]
    assert found.title == "Notes" and found.tokens and found.tools[1].title == "Write"


def test_servers_that_do_not_work(tmp_path: Path) -> None:
    dead = probe(_python("dies"))
    assert dead.problem == "mcp_ended" and dead.output == ("missing module: canary",)
    assert probe(_python("silent"), seconds=0.5).problem == "mcp_timeout"
    refused = probe(_python("refuses"))
    assert (refused.problem, refused.params) == ("mcp_refused", {"status": "-32000"})
    assert probe(Server(transport="stdio", command="/no/such/program")).problem == "mcp_not_started"
    assert probe(Server(transport="stdio")).problem == "toolkit_no_command"


def test_a_server_gets_only_the_environment_it_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NAME", "from this process")
    assert probe(_python()).title == "fake"
    assert (
        probe(_python(), environ={"NAME": "from the shell", "PATH": os.environ["PATH"]}).title
        == "from the shell"
    )


@pytest.fixture
def remote() -> Iterator[Any]:
    with site() as state:
        yield state


def test_a_remote_server(remote: Any) -> None:
    url = f"http://127.0.0.1:{remote.port}"
    hello = {"jsonrpc": "2.0", "id": 1, "result": {"capabilities": {}, "serverInfo": {"name": "R"}}}
    remote.replies |= {
        "/ok": (200, json.dumps(hello).encode()),
        "/login": (401, b"{}"),
        "/gone": (404, b"{}"),
        "/page": (200, b"<html>"),
    }
    server = Server(transport="http", url=f"{url}/ok", headers={"Authorization": SECRET})
    assert probe(server).title == "R" and probe(server).problem is None
    assert remote.requests[0][2]["authorization"] == SECRET
    for path, problem in (("login", "mcp_needs_login"), ("gone", "mcp_refused"), ("page", "mcp_not_mcp")):
        assert probe(Server(transport="http", url=f"{url}/{path}")).problem == problem
    assert probe(Server(transport="http", url="http://127.0.0.1:1/")).problem == "mcp_unreachable"
    assert probe(Server(transport="sse", url=f"{url}/sse")).problem == "mcp_old_transport"


def test_checking_what_was_pasted_or_is_installed(home: Path) -> None:
    text = json.dumps(
        {"mcpServers": {"notes": {"command": sys.executable, "args": [FAKE], "env": {"K": SECRET}}}}
    )
    out = device.scan(home, TOOLS, {"check": {"text": text}})
    (found,) = out["found"]
    assert found["name"] == "notes" and found["reason"] is None and len(found["tools"]) == 2
    assert found["complete"]["env"] == {"K": SECRET} and SECRET not in json.dumps(found["server"])
    wrong = device.scan(home, TOOLS, {"check": {"text": "what is this?\nno"}})
    assert wrong["reason"]["code"] == "toolkit_paste_unreadable"
    assert device.scan(home, TOOLS, {"check": {"name": "gone"}})["reason"]["code"] == "toolkit_not_found"
    server = {"transport": "stdio", "command": "/no/such/program"}
    failed = device.scan(home, TOOLS, {"check": {"server": server, "name": "x"}})["found"][0]
    assert failed["reason"]["code"] == "mcp_not_started" and "complete" not in failed


# ------------------------------------------------------------------ pasting


READERS = [tool.toolkit.mcp.entry.read for tool in TOOLS if tool.toolkit.mcp]


@pytest.mark.parametrize(
    ("text", "name", "transport"),
    [
        ("https://mcp.example.com/github", "example", "http"),
        ("https://mcp.linear.app/sse", "linear", "sse"),
        ("npx -y @playwright/mcp@latest --headless", "playwright", "stdio"),
        ("TOKEN=abc uvx mcp-server-fetch", "fetch", "stdio"),
        ("docker run -i --rm mcp/postgres", "postgres", "stdio"),
        ('{"mcpServers": {"a": {"command": "x"}}}', "a", "stdio"),
        ('{"a": {"serverUrl": "https://x.example/mcp"}}', "a", "http"),
        ('{"command": "npx", "args": ["db-mcp"]}', "db", "stdio"),
        ('[mcp_servers.docs]\ncommand = "x"\n', "docs", "stdio"),
    ],
)
def test_pasted_servers(text: str, name: str, transport: str) -> None:
    (found,) = read_paste(text, READERS)
    assert (found.name, found.server.transport) == (name, transport) and found.server.problem is None


@pytest.mark.parametrize("text", ["", "{", "{}", '{"a": 1}', "[mcp_servers", "a\nb", "'open", "X=1"])
def test_pasted_nonsense(text: str) -> None:
    with pytest.raises(EditFailed) as caught:
        read_paste(text, READERS)
    assert caught.value.code == "toolkit_paste_unreadable"


# ------------------------------------------------------------------ the real tools' formats


NATIVE: dict[str, tuple[str, str]] = {
    # provider: its file, with a local and a remote server
    "codex": (
        ".codex/config.toml",
        '# mine\nmodel = "m"\n[mcp_servers.one]\ncommand = "npx"\nargs = ["a"]\nstartup_timeout_sec = 9\n'
        '[mcp_servers.two]\nurl = "https://x.example/mcp"\nhttp_headers = { K = "v" }\nenabled = false\n',
    ),
    "claude": (
        ".claude.json",
        '{"oauthAccount": {"x": 1}, "mcpServers": {'
        '"one": {"type": "stdio", "command": "npx", "args": ["a"], "env": {}},'
        ' "two": {"type": "http", "url": "https://x.example/mcp", "headers": {"K": "v"}}}}',
    ),
    "antigravity": (
        ".gemini/config/mcp_config.json",
        '{"mcpServers": {"one": {"command": "npx", "args": ["a"], "timeoutSeconds": 9},'
        ' "two": {"serverUrl": "https://x.example/mcp", "headers": {"K": "v"}, "disabled": true}}}',
    ),
    "grok": (
        ".grok/config.toml",
        '[mcp_servers.one]\ncommand = "npx"\nargs = ["a"]\n'
        '[mcp_servers.two]\nurl = "https://x.example/mcp"\nenabled = false\n'
        '[mcp_servers.two.headers]\nK = "v"\n',
    ),
    "copilot": (
        ".copilot/mcp-config.json",
        '{"mcpServers": {"one": {"type": "local", "command": "npx", "args": ["a"], "tools": ["*"]},'
        ' "two": {"type": "http", "url": "https://x.example/mcp", "headers": {"K": "v"},'
        ' "tools": ["read"]}}}',
    ),
    "kimi_code": (
        ".kimi-code/mcp.json",
        '{"mcpServers": {"one": {"command": "npx", "args": ["a"], "deferred": true},'
        ' "two": {"url": "https://x.example/mcp", "headers": {"K": "v"}, "enabled": false}}}',
    ),
    "opencode": (
        ".config/opencode/opencode.jsonc",
        '{\n  // mine\n  "mcp": {"one": {"type": "local", "command": ["npx", "a"], "timeout": 9},\n'
        '    "two": {"type": "remote", "url": "https://x.example/mcp", "headers": {"K": "v"},\n'
        '    "enabled": false}},\n}\n',
    ),
    "gemini": (
        ".gemini/settings.json",
        '{"theme": "dark", "mcpServers": {'
        '"one": {"command": "npx", "args": ["a"], "env": {}},'
        ' "two": {"url": "https://x.example/mcp", "headers": {"K": "v"}}}}',
    ),
    "workbuddy": (
        ".workbuddy/mcp.json",
        '{"mcpServers": {'
        '"one": {"command": "npx", "args": ["a"], "env": {}},'
        ' "two": {"url": "https://x.example/mcp", "headers": {"K": "v"}}}}',
    ),
    "deepseek_dsh": (
        ".dsh/mcp.json",
        '{"mcpServers": {'
        '"one": {"command": "npx", "args": ["a"], "env": {}},'
        ' "two": {"url": "https://x.example/mcp", "headers": {"K": "v"}}}}',
    ),
    "trae": (
        ".trae/mcp.json",
        '{"mcpServers": {'
        '"one": {"command": "npx", "args": ["a"], "env": {}},'
        ' "two": {"url": "https://x.example/mcp", "headers": {"K": "v"}}}}',
    ),
}


def _native(provider: str) -> Any:
    module = __import__(f"thingprism.integrations.providers.{provider}.toolkit", fromlist=["TOOLKIT"])
    return Tool(provider, module.TOOLKIT)


@pytest.mark.parametrize("provider", NATIVE)
def test_the_format_of_every_tool(provider: str, tmp_path: Path) -> None:
    path, text = NATIVE[provider]
    tool = _native(provider)
    (tmp_path / tool.toolkit.home).mkdir(parents=True)
    file = tmp_path / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    state = device.scan(tmp_path, [tool], {"with_secrets": True})
    found = {entry["name"]: entry for entry in state["mcp"]}
    assert not state["problems"]
    one, two = found["one"]["complete"], found["two"]["complete"]
    assert (one["transport"], one["command"], one["args"]) == ("stdio", "npx", ["a"]) and found["one"][
        "enabled"
    ]
    assert (two["transport"], two["url"], two["headers"]) == ("http", "https://x.example/mcp", {"K": "v"})
    has_switch = tool.toolkit.mcp.entry.off is not None
    assert found["two"]["enabled"] is not has_switch

    new = {"transport": "stdio", "command": "uvx", "args": ["z"], "env": {"E": "1"}}
    out = device.apply(
        tmp_path,
        [tool],
        {
            "changes": [
                _switch("mcp", "two", provider, True),
                _switch("mcp", "one", provider, False),
                _switch("mcp", "three", provider, True, server=new),
            ]
        },
    )
    assert all(r["ok"] for r in out["results"]), out["results"]
    assert {e["name"]: e["enabled"] for e in out["state"]["mcp"]} == {
        "one": False,
        "two": True,
        "three": True,
    }
    out = device.apply(
        tmp_path,
        [tool],
        {
            "with_secrets": True,
            "changes": [
                _switch("mcp", "one", provider, True),
                _switch("mcp", "three", provider, False),
                {"op": "remove", "kind": "mcp", "name": "three"},
            ],
        },
    )
    again = {entry["name"]: entry for entry in out["state"]["mcp"]}
    assert again["one"]["complete"] == one and again["two"]["complete"] == two and "three" not in again
    after = file.read_text()
    if provider == "codex":
        assert "# mine" in after and tomllib.loads(after)["mcp_servers"]["one"]["startup_timeout_sec"] == 9
    if provider == "claude":
        assert json.loads(after)["oauthAccount"] == {"x": 1}
    if provider == "opencode":
        assert (
            "// mine" in after
            and '"timeout": 9' in after
            and not (tmp_path / ".config/opencode/opencode.json").exists()
        )


def test_a_tool_that_is_not_here_has_no_skills(tmp_path: Path) -> None:
    """It would read the skills of the others, but nobody wants to be told of a tool they do not have."""
    skill = tmp_path / ".claude" / "skills" / "review"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: Review\ndescription: Looks\n---\nLook.")
    tools = [_native("claude"), _native("opencode")]

    def who() -> list[tuple[str, bool]]:
        found = device.scan(tmp_path, tools, {})["skills"]
        return sorted((entry["provider"], entry["fixed"]) for entry in found)

    assert who() == [("claude", False)]
    (tmp_path / ".config" / "opencode").mkdir(parents=True)
    assert who() == [("claude", False), ("opencode", True)], "it cannot be switched off for that one alone"


def test_every_tool_with_files_is_covered() -> None:
    attached = {provider.id for provider in registry.all() if provider.toolkit is not None}
    assert attached <= NATIVE.keys() and {"codex", "claude"} <= attached


# ------------------------------------------------------------------ single tools, folders


def test_single_tools_are_switched_off_where_that_is_possible(tmp_path: Path) -> None:
    codex, claude = _native("codex"), _native("claude")
    for tool in (codex, claude):
        (tmp_path / tool.toolkit.home).mkdir()
        (tmp_path / NATIVE[tool.id][0]).write_text(NATIVE[tool.id][1])
    changes = [{"op": "tools", "name": "one", "off": ["write"]}]
    state = device.apply(tmp_path, [codex, claude], {"changes": changes})["state"]
    off = {entry["provider"]: entry["tools_off"] for entry in state["mcp"] if entry["name"] == "one"}
    assert off == {"codex": ["write"], "claude": None}
    changes = [{"op": "tools", "name": "one", "off": []}, _switch("mcp", "one", "codex", False)]
    device.apply(tmp_path, [codex, claude], {"changes": changes})
    assert "disabled_tools" not in (tmp_path / ".codex/config.toml").read_text()


def test_a_skill_from_a_folder_of_the_computer(home: Path) -> None:
    source = _skill(home / "code", "mine", tool__sh="echo")
    shown = device.scan(home, TOOLS, {"check": {"folder": "~/code/mine"}})["skill"]
    assert shown["title"] == "mine title" and shown["script_files"] == ["tool.sh"] and "Body" in shown["text"]
    out = _apply(home, {"op": "install", "name": "mine", "folder": str(source)})
    assert out["results"][0]["ok"] and (home / ".thingprism/skills/mine/tool.sh").is_file()
    assert device.scan(home, TOOLS, {"check": {"skill": "mine"}})["skill"]["digest"] == shown["digest"]
    for check in (
        {"folder": "~/nowhere"},
        {"folder": "code/mine"},
        {"skill": "../code/mine"},
        {"skill": "no"},
    ):
        assert device.scan(home, TOOLS, {"check": check})["reason"]["code"].startswith("toolkit_")
