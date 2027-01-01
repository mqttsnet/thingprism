"""The toolkit API with a computer that really changes files, in a temporary home directory."""

import io
import json
import sys
import threading
import uuid
import zipfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.redact import redact
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.toolkit import device, skills
from thingprism.integrations.toolkit.github import Place, read_address
from thingprism.integrations.toolkit.servers import Server
from thingprism.modules.devices import service as devices
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.sharing import service as sharing
from thingprism.modules.sharing.schemas import ShareRef
from thingprism.modules.toolkit.models import ToolkitItem
from thingprism.modules.toolkit.worker import SkillUpdates
from thingprism.runner.protocol import Ask, CommandResult

from .conftest import add_member, login_as
from .hub import Computer, Hub
from .test_toolkit_device import FAKE, SECRET

A, B = "claude", "codex"


class Working:
    """Answers the toolkit commands of a computer like its runner would."""

    def __init__(self, hub: Hub, computer: Computer, home: Path) -> None:
        self.hub = hub
        self.computer = computer
        self.home = home
        self.payloads: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        taken: list[uuid.UUID] = []
        while not self._stop.is_set():
            with self.hub.session() as session:
                work = devices.next_commands(session, self.computer.id, Ask(working=taken))
            for command in work.commands:
                taken.append(command.id)
                if not command.kind.startswith("toolkit_"):  # the server asks for other things by itself
                    continue
                self.payloads.append(command.payload)
                run = device.scan if command.kind == "toolkit_scan" else device.apply
                result = run(self.home, registry.all(), command.payload)
                with self.hub.session() as session:
                    done = CommandResult(
                        id=command.id, ok=True, final=True, result=json.loads(json.dumps(result))
                    )
                    devices.answer(session, self.computer.id, done)
            self._stop.wait(0.02)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(5)

    def claude(self) -> dict[str, Any]:
        return json.loads((self.home / ".claude.json").read_text())["mcpServers"]


@pytest.fixture
def home(tmp_path: Path) -> Path:
    for name in (".claude", ".codex"):
        (tmp_path / name).mkdir()
    docs = {"type": "stdio", "command": sys.executable, "args": [FAKE], "env": {"TOKEN": SECRET}}
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"docs": docs}}))
    skill = tmp_path / ".claude/skills/review"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: Review\ndescription: Looks\n---\nLook closely.")
    (skill / "run.sh").write_text("echo")
    return tmp_path


@pytest.fixture
def here(hub: Hub, home: Path) -> Iterator[Working]:
    working = Working(hub, hub.computer(), home)
    yield working
    working.close()


def _items(hub: Hub, kind: str | None = None) -> dict[str, dict[str, Any]]:
    params = {"kind": kind} if kind else {}
    return {item["name"]: item for item in hub.call("GET", "/toolkit", params=params)}


def _sync(hub: Hub) -> dict[str, Any]:
    return hub.call("POST", "/toolkit/sync")


# ------------------------------------------------------------------ what is there


def test_everything_the_tools_have_is_listed(hub: Hub, here: Working) -> None:
    result = _sync(hub)
    assert {item["name"] for item in result["added"]} == {"docs", "Review"} and result["changed"] == 0
    items = _items(hub)
    docs, review = items["docs"], items["Review"]
    assert docs["enabled_for"] == [A] and docs["source"] == {"code": "claude", "text": "Claude Code"}
    assert (docs["kind"], docs["status"], docs["builtin"]) == ("mcp", "ok", False)
    assert (review["description"], review["scripts"], review["enabled_for"]) == ("Looks", 1, [A])
    assert list(_items(hub, "skill")) == ["Review"]
    detail = hub.call("GET", f"/toolkit/{docs['id']}")
    assert (
        detail["transport"] == "local"
        and redact(FAKE) in detail["address"]
        and detail["secret_label"] == "TOKEN"
    )
    assert SECRET not in json.dumps(detail)
    skill = hub.call("GET", f"/toolkit/{review['id']}")
    assert "Look closely." in skill["content"] and skill["script_files"] == ["run.sh"]
    with hub.session() as session:
        for row in session.scalars(select(ToolkitItem)):
            assert SECRET not in str(vars(row))
    again = _sync(hub)
    assert (again["added"], again["changed"]) == ([], 0)

    sources = {s["id"]: s for s in hub.call("GET", "/toolkit/sources")}
    assert sources["claude"]["count"] == 2 and sources["claude"]["path"] == "~/.claude"
    assert sources["cc_switch"]["name"] == "CC Switch" and not sources["cc_switch"]["present"]
    hub.call("PUT", "/toolkit/sources", json=[{"id": "claude", "enabled": False}])
    assert _items(hub) == {}
    hub.call("PUT", "/toolkit/sources", json=[{"id": "claude", "enabled": True}])
    assert len(_items(hub)) == 2


def test_the_home_directory_is_not_shown() -> None:
    server = Server(
        transport="stdio",
        command="/Users/someone/.venv/bin/python",
        args=("/home/someone/tools/server.py",),
        cwd="/Users/someone/project",
    )
    shown = server.without_secrets()
    assert "someone" not in json.dumps(shown)
    assert shown["command"].endswith("/.venv/bin/python") and shown["cwd"].endswith("/project")
    assert server.as_dict()["command"] == "/Users/someone/.venv/bin/python"


def test_other_programs_changes_show_up(hub: Hub, here: Working) -> None:
    _sync(hub)
    config = json.loads((here.home / ".claude.json").read_text())
    config["mcpServers"] = {"web": {"type": "http", "url": "https://mcp.example/x"}}
    (here.home / ".claude.json").write_text(json.dumps(config))
    result = _sync(hub)
    assert [item["name"] for item in result["added"]] == ["web"] and result["changed"] == 1
    assert set(_items(hub)) == {"web", "Review"}


# ------------------------------------------------------------------ switching


def test_switching_writes_the_tools_files(hub: Hub, here: Working) -> None:
    _sync(hub)
    docs = _items(hub)["docs"]
    path = f"/toolkit/{docs['id']}/enabled"
    on = hub.call("PUT", path, json={"provider": B, "enabled": True})
    assert on["enabled_for"] == [A, B] or on["enabled_for"] == [B, A]
    config = (here.home / ".codex/config.toml").read_text()
    assert "[mcp_servers.docs" in config and SECRET in config
    off = hub.call("PUT", path, json={"provider": A, "enabled": False})
    assert off["enabled_for"] == [B] and off["id"] == docs["id"] and here.claude() == {}
    hub.call("PUT", path, json={"provider": B, "enabled": False})
    assert _items(hub)["docs"]["enabled_for"] == []  # still listed, so that it can be switched on again
    assert hub.call("PUT", path, json={"provider": A, "enabled": True})["enabled_for"] == [A]
    assert here.claude()["docs"]["env"] == {"TOKEN": SECRET}
    wrong = hub.refused("PUT", path, json={"provider": "deepseek", "enabled": True})
    assert wrong["code"] == "toolkit_not_supported"


def test_a_whole_column_and_back(hub: Hub, here: Working) -> None:
    _sync(hub)
    body = {"kind": "skill", "provider": B, "enabled": True}
    result = hub.call("PUT", "/toolkit/columns", json=body)
    assert len(result["changed"]) == 1 and result["failed"] == []
    assert _items(hub)["Review"]["enabled_for"].count(B) == 1
    ours = here.home / ".thingprism/skills/review"
    for tool in (".claude", ".codex"):  # one copy for both
        assert (here.home / tool / "skills/review").resolve() == ours.resolve()
    assert hub.call("PUT", "/toolkit/columns", json=body)["changed"] == []
    for item_id in result["changed"]:
        hub.call("PUT", f"/toolkit/{item_id}/enabled", json={"provider": B, "enabled": False})
    assert _items(hub)["Review"]["enabled_for"] == [A]


def test_a_computer_that_is_off_says_so(hub: Hub, here: Working) -> None:
    _sync(hub)
    docs = _items(hub)["docs"]
    here.close()
    here.computer.set(last_seen_at=utcnow() - timedelta(hours=1))
    refused = hub.refused("PUT", f"/toolkit/{docs['id']}/enabled", json={"provider": B, "enabled": True})
    assert refused["code"] == "device_offline" and not (here.home / ".codex/config.toml").exists()
    assert len(_items(hub)) == 2  # what was known stays
    assert hub.call("GET", f"/toolkit/{_items(hub)['Review']['id']}")["content"] is None


# ------------------------------------------------------------------ adding


def test_adding_a_server(hub: Hub, here: Working) -> None:
    text = json.dumps(
        {"mcpServers": {"notes": {"command": sys.executable, "args": [FAKE], "env": {"K": SECRET}}}}
    )
    preview = hub.call("POST", "/toolkit/check", json={"kind": "mcp", "text": text})
    assert preview["name"] == "notes" and [t["name"] for t in preview["tools"]] == ["read", "write"]
    assert preview["problem"] is None and preview["tokens"] and SECRET not in json.dumps(preview)
    tools = [{**preview["tools"][0]}, {**preview["tools"][1], "enabled": False}]
    body = {"kind": "mcp", "text": text, "enabled_for": [A, B], "tools": tools}
    added = hub.call("POST", "/toolkit", status=201, json=body)
    assert set(added["enabled_for"]) == {A, B} and added["source"]["code"] == "own"
    assert [t["enabled"] for t in added["tools"]] == [True, False]
    assert here.claude()["notes"]["env"] == {"K": SECRET}
    assert 'disabled_tools = ["write"]' in (here.home / ".codex/config.toml").read_text()
    with hub.session() as session:
        row = session.scalars(select(ToolkitItem).where(ToolkitItem.name == "notes")).one()
        assert row.complete_sealed and SECRET not in str(vars(row))
    assert hub.refused("POST", "/toolkit", json=body)["code"] == "toolkit_exists"

    # Off everywhere it is still known here, also when its entry is gone from the files.
    path = f"/toolkit/{added['id']}"
    for provider in (A, B):
        hub.call("PUT", f"{path}/enabled", json={"provider": provider, "enabled": False})
    (here.home / ".thingprism/mcp.json").unlink(missing_ok=True)
    (here.home / ".codex/config.toml").unlink()
    _sync(hub)
    assert _items(hub)["notes"]["enabled_for"] == []
    hub.call("PUT", f"{path}/enabled", json={"provider": A, "enabled": True})
    assert here.claude()["notes"]["env"] == {"K": SECRET}

    tested = hub.call("POST", f"{path}/test")
    assert tested["status"] == "ok" and tested["tokens"] and len(tested["tools"]) == 2
    hub.call("DELETE", path, status=204)
    assert "notes" not in _items(hub) and "notes" not in here.claude()
    assert hub.refused("GET", path)["code"] == "toolkit_item_not_found"


def test_what_does_not_work_is_explained_and_may_still_be_added(hub: Hub, here: Working) -> None:
    def check(text: str) -> dict[str, Any]:
        return hub.call("POST", "/toolkit/check", json={"kind": "mcp", "text": text})

    assert check("/no/such/program --x")["problem"]["code"] == "mcp_not_started"
    assert check("nonsense\nmore")["problem"]["code"] == "toolkit_paste_unreadable"
    several = check(
        json.dumps({"mcpServers": {"a": {"command": "x"}, "b": {"url": "https://b.example/mcp"}}})
    )
    assert several["problem"]["code"] == "toolkit_many_found" and [c["name"] for c in several["choices"]] == [
        "a",
        "b",
    ]
    choice = several["choices"][0]["text"]
    added = hub.call("POST", "/toolkit", status=201, json={"kind": "mcp", "text": choice, "enabled_for": [A]})
    failed = hub.call("POST", f"/toolkit/{added['id']}/test")
    assert (failed["status"], failed["status_reason"]["code"]) == ("failed", "mcp_not_started")
    bad = {"kind": "mcp", "text": "https://x.example/mcp", "name": "no spaces please"}
    assert hub.refused("POST", "/toolkit", json=bad)["code"] == "toolkit_bad_name"


def test_different_forms_are_settled(hub: Hub, here: Working) -> None:
    (here.home / ".codex/config.toml").write_text('# mine\n[mcp_servers.docs]\ncommand = "other"\n')
    _sync(hub)
    docs = _items(hub)["docs"]
    assert docs["status"] == "differs" and docs["differs_in"] in (A, B)
    settled = hub.call("POST", f"/toolkit/{docs['id']}/unify", json={"provider": A})
    assert settled["status"] == "ok" and settled["differs_in"] is None
    config = (here.home / ".codex/config.toml").read_text()
    assert "# mine" in config and sys.executable in config and "other" not in config


def test_rules_are_written_changed_and_taken_out(hub: Hub, here: Working) -> None:
    (here.home / ".claude/CLAUDE.md").write_text("My own.\n")
    body = {"kind": "rule", "name": "通用", "text": "用中文回答", "enabled_for": [A, B]}
    rule = hub.call("POST", "/toolkit", status=201, json=body)
    assert set(rule["enabled_for"]) == {A, B} and rule["description"] == "用中文回答"
    path = f"/toolkit/{rule['id']}"
    assert "用中文回答" in (here.home / ".codex/AGENTS.md").read_text()
    hub.call("PATCH", path, json={"content": "用中文回答，先看再改"})
    assert "先看再改" in (here.home / ".claude/CLAUDE.md").read_text()
    assert hub.call("GET", path)["content"] == "用中文回答，先看再改"
    # Edited in the tool's own file: that is a difference, and it can be settled.
    file = here.home / ".claude/CLAUDE.md"
    file.write_text(file.read_text().replace("先看再改", "随便"))
    _sync(hub)
    assert _items(hub)["通用"]["differs_in"] == A
    assert hub.call("POST", f"{path}/unify", json={})["status"] == "ok" and "先看再改" in file.read_text()
    hub.call("DELETE", path, status=204)
    assert file.read_text() == "My own.\n"
    assert hub.refused("POST", "/toolkit", json={"kind": "rule", "text": "  "})["code"] == "toolkit_no_text"


# ------------------------------------------------------------------ skills from GitHub


class GitHub:
    """Two addresses of GitHub, and one repository."""

    def __init__(self) -> None:
        self.commit = "a" * 40
        self.files = {
            "skills/polish/SKILL.md": "---\nname: Polish\ndescription: Shines\nversion: 1.0\n---\nv1",
            "skills/polish/go.py": "print(1)",
            "skills/other/SKILL.md": "---\nname: Other\n---\n",
            "README.md": "x",
        }
        self.asked: list[str] = []
        self.earlier: dict[str, dict[str, str]] = {}
        """Commits before this one, for who asks for them by name."""

    def next(self, letter: str, **files: str | None) -> None:
        """Another version of ``polish``. ``None`` takes a file away."""
        self.earlier[self.commit] = dict(self.files)
        self.commit = letter * 40
        for name, text in files.items():
            path = f"skills/polish/{name.replace('__', '.')}"
            if text is None:
                del self.files[path]
            else:
                self.files[path] = text

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(str(request.url))
        assert request.url.host in ("api.github.com", "codeload.github.com")
        if request.url.path.endswith("/commits"):
            if "nobody" in request.url.path:
                return httpx2.Response(404, json={})
            wanted = request.url.params.get("sha")
            if wanted and len(wanted) == 40 and wanted not in (self.commit, *self.earlier):
                return httpx2.Response(422, json={})
            return httpx2.Response(200, json=[{"sha": wanted if wanted in self.earlier else self.commit}])
        commit = request.url.path.rsplit("/", 1)[-1]
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for path, text in self.earlier.get(commit, self.files).items():
                archive.writestr(f"repo-{commit}/{path}", text)
        return httpx2.Response(200, content=data.getvalue())


@pytest.fixture
def github(app: FastAPI) -> GitHub:
    found = GitHub()
    app.state.outbound = type(app.state.outbound)(transport=httpx2.MockTransport(found.handle))
    return found


def test_a_skill_from_github_and_its_next_version(hub: Hub, here: Working, github: GitHub) -> None:
    repo = "https://github.com/example/skills"
    many = hub.call("POST", "/toolkit/check", json={"kind": "skill", "text": repo})
    assert [c["name"] for c in many["choices"]] == ["other", "polish"] and many["problem"]["params"] == {
        "count": 2
    }
    text = f"{repo}/tree/main/skills/polish"
    preview = hub.call("POST", "/toolkit/check", json={"kind": "skill", "text": text})
    assert (preview["name"], preview["description"], preview["scripts"]) == ("polish", "Shines", 1)
    added = hub.call("POST", "/toolkit", status=201, json={"kind": "skill", "text": text, "enabled_for": [A]})
    assert (added["name"], added["version"], added["source"]["code"]) == ("Polish", "1.0", "github")
    assert added["enabled_for"] == [A] and (here.home / ".claude/skills/polish/go.py").is_file()

    path = f"/toolkit/{added['id']}"
    assert hub.refused("POST", f"{path}/update")["code"] == "toolkit_no_update"
    github.commit = "b" * 40
    github.files["skills/polish/SKILL.md"] = "---\nname: Polish\ndescription: Shines more\n---\nv2"
    renewed = hub.call("POST", f"{path}/update")
    assert renewed["version"] == "b" * 7 and renewed["description"] == "Shines more"
    assert "v2" in (here.home / ".claude/skills/polish/SKILL.md").read_text()
    review = _items(hub)["Review"]
    assert hub.refused("POST", f"/toolkit/{review['id']}/update")["code"] == "toolkit_not_from_github"
    for text, code in (("nobody/x", "toolkit_repo_not_found"), ("example/skills/none", "toolkit_no_skill")):
        assert (
            hub.call("POST", "/toolkit/check", json={"kind": "skill", "text": text})["problem"]["code"]
            == code
        )


def _polish(hub: Hub, **more: Any) -> str:
    text = "https://github.com/example/skills/tree/main/skills/polish"
    body = {"kind": "skill", "text": text, "enabled_for": [A]} | more
    return f"/toolkit/{hub.call('POST', '/toolkit', status=201, json=body)['id']}"


def test_what_somebody_has_changed_in_a_skill_is_not_replaced_unasked(
    hub: Hub, here: Working, github: GitHub
) -> None:
    path, skill = _polish(hub), here.home / ".claude/skills/polish"
    github.next("b", SKILL__md="---\nname: Polish\n---\nv2", go__py=None, run__sh="echo 2")
    (skill / "SKILL.md").write_text("mine")
    (skill / "notes.md").write_text("also mine")
    refused = hub.refused("POST", f"{path}/update")
    assert (refused["code"], refused["params"]) == ("toolkit_changed_here", {"count": 2})
    assert refused["details"] == {"files": ["SKILL.md", "notes.md"]}
    assert (skill / "SKILL.md").read_text() == "mine", "nothing has happened yet"
    assert hub.call("GET", path)["last_update"] is None

    renewed = hub.call("POST", f"{path}/update", json={"replace": True})
    assert "v2" in (skill / "SKILL.md").read_text() and not (skill / "notes.md").exists()
    last = renewed["last_update"]
    assert (last["version_before"], last["version"]) == ("1.0", "b" * 7)
    assert [last[part] for part in ("changed", "added", "removed", "scripts")] == [
        ["SKILL.md"], ["run.sh"], ["go.py"], ["run.sh"],
    ]  # fmt: skip
    kept = Path(last["backup"])
    assert kept.is_relative_to(here.home / ".thingprism/backups")
    assert (kept / "SKILL.md").read_text() == "mine" and (kept / "notes.md").read_text() == "also mine"
    assert hub.call("GET", path)["last_update"] == last

    # As it was installed now: the next one comes without a question, and only that is remembered.
    github.next("c", run__sh="echo 3")
    last = hub.call("POST", f"{path}/update")["last_update"]
    assert (last["changed"], last["added"], last["scripts"]) == (["run.sh"], [], [])


def test_a_big_file_in_a_skill_is_named_and_not_read(
    hub: Hub, here: Working, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, skill = _polish(hub), here.home / ".claude/skills/polish"
    github.next("b", SKILL__md="v2")
    (skill / "model.bin").write_bytes(b"x")
    (skill / "go.py").write_bytes(b"x" * 2000)
    monkeypatch.setattr(skills, "MAX_BYTES", 1000)
    mark = skills._fingerprint

    def reads(data: bytes) -> str:
        assert not data.startswith(b"x"), "nobody has to read this"
        return mark(data)

    monkeypatch.setattr(skills, "_fingerprint", reads)
    assert hub.refused("POST", f"{path}/update")["details"] == {"files": ["go.py", "model.bin"]}


def test_what_is_no_change_of_a_skill(hub: Hub, here: Working, github: GitHub) -> None:
    github.files["skills/polish/SKILL.md"] = "---\nname: Polish\n---\none\ntwo\n"
    path, skill = _polish(hub), here.home / ".claude/skills/polish"
    (skill / "SKILL.md").write_bytes((skill / "SKILL.md").read_bytes().replace(b"\n", b"\r\n"))
    (skill / "__pycache__").mkdir()
    (skill / "__pycache__/go.pyc").write_bytes(b"x")
    (skill / ".DS_Store").write_bytes(b"x")
    github.next("b", SKILL__md="v2")
    assert hub.call("POST", f"{path}/update")["last_update"]["changed"] == ["SKILL.md"]


def test_a_skill_from_before_is_compared_with_the_version_it_had(
    hub: Hub, here: Working, github: GitHub
) -> None:
    path, skill = _polish(hub), here.home / ".claude/skills/polish"

    def forget() -> None:
        with hub.session() as session:
            for row in session.scalars(select(ToolkitItem).where(ToolkitItem.name == "polish")):
                row.origin = {k: v for k, v in (row.origin or {}).items() if k != "installed"}

    forget()
    github.next("b", go__py="print(2)")
    assert hub.call("POST", f"{path}/update")["last_update"]["changed"] == ["go.py"]
    forget()
    github.next("c", go__py="print(3)")
    (skill / "go.py").write_text("mine")
    assert hub.refused("POST", f"{path}/update")["details"] == {"files": ["go.py"]}
    github.earlier.clear()  # its author has rewritten the history
    assert hub.refused("POST", f"{path}/update")["code"] == "toolkit_maybe_changed"
    assert (skill / "go.py").read_text() == "mine"
    last = hub.call("POST", f"{path}/update", json={"replace": True})["last_update"]
    assert (last["added"], last["scripts"]) == ([], []), "what was there before is not known"
    assert (Path(last["backup"]) / "go.py").read_text() == "mine"


def test_a_copy_that_somebody_has_changed_is_kept(hub: Hub, here: Working, github: GitHub) -> None:
    """Copilot has copies and no links."""
    (here.home / ".copilot").mkdir(exist_ok=True)
    path = _polish(hub, enabled_for=[A, "copilot"])
    (copy,) = [p for p in here.home.glob(".copilot/**/polish") if p.is_dir()]
    (copy / "SKILL.md").write_text("mine, in Copilot")
    github.next("b", go__py="print(2)")
    assert hub.refused("POST", f"{path}/update")["details"] == {"files": ["SKILL.md"]}
    hub.call("POST", f"{path}/update", json={"replace": True})
    assert (copy / "go.py").read_text() == "print(2)"
    kept = [p.read_text() for p in (here.home / ".thingprism/backups/skills").glob("polish.*/SKILL.md")]
    assert "mine, in Copilot" in kept


def test_a_computer_with_an_earlier_version_updates_as_before(
    hub: Hub, here: Working, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _polish(hub)
    github.next("b", go__py="print(2)")
    monkeypatch.setattr(device, "scan", lambda *args: {"reason": None, "skill": {}})
    assert hub.call("POST", f"{path}/update")["version"] == "1.0"


def test_newer_versions_are_found_once_a_day(hub: Hub, here: Working, github: GitHub) -> None:
    text = "https://github.com/example/skills/tree/main/skills/polish"
    for share in (False, True):
        body = {"kind": "skill", "text": text, "share": share}
        hub.call("POST", "/toolkit", status=201, json=body)
    found = SkillUpdates(hub.app.state.session_factory, transport=httpx2.MockTransport(github.handle))
    now = utcnow()

    def versions() -> list[str | None]:
        with hub.session() as session:
            return [row.update_to for row in session.scalars(select(ToolkitItem)) if row.origin]

    github.asked.clear()
    found.round(now)
    assert versions() == [None, None] and len(github.asked) == 1  # one question for both
    github.commit = "c" * 40
    found.round(now + timedelta(hours=23))
    assert versions() == [None, None] and len(github.asked) == 1
    found.round(now + timedelta(hours=25))
    assert versions() == ["c" * 7] * 2
    item = _items(hub)["Polish"]
    assert item["update_to"] == "c" * 7
    assert hub.call("POST", f"/toolkit/{item['id']}/update")["update_to"] is None
    assert not [url for url in github.asked[:2] if "codeload" in url]  # looking takes nothing down


def test_github_that_refuses_is_left_in_peace(hub: Hub, here: Working, github: GitHub) -> None:
    text = "https://github.com/example/skills/tree/main/skills/polish"
    hub.call("POST", "/toolkit", status=201, json={"kind": "skill", "text": text})
    asked: list[str] = []

    def answers(status: int) -> SkillUpdates:
        def handle(request: httpx2.Request) -> httpx2.Response:
            asked.append(str(request.url))
            return httpx2.Response(status, json={})

        return SkillUpdates(hub.app.state.session_factory, transport=httpx2.MockTransport(handle))

    now = utcnow()
    answers(403).round(now)
    with hub.session() as session:
        row = session.scalars(select(ToolkitItem).where(ToolkitItem.name == "polish")).one()
        assert row.checked_at is None  # asked again next hour
    answers(404).round(now)
    answers(404).round(now)
    assert len(asked) == 2
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        codes = [row.code for row in session.scalars(select(LogEventRow))]
    assert codes.count("toolkit.update_check_failed") == 1


def test_a_skill_from_a_folder(hub: Hub, here: Working) -> None:
    folder = here.home / "code/mine"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: Mine\n---\n")
    preview = hub.call("POST", "/toolkit/check", json={"kind": "skill", "text": "~/code/mine"})
    assert preview["name"] == "mine" and preview["problem"] is None
    body = {"kind": "skill", "text": "~/code/mine", "enabled_for": [B]}
    assert hub.call("POST", "/toolkit", status=201, json=body)["enabled_for"] == [B]
    missing = hub.call("POST", "/toolkit/check", json={"kind": "skill", "text": "~/nowhere"})
    assert missing["problem"]["code"] == "toolkit_no_skill"
    assert hub.refused("POST", "/toolkit", json={**body, "text": "~/nowhere"})["code"] == "toolkit_no_skill"


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("https://github.com/a/b", Place("a/b")),
        ("https://github.com/a/b.git", Place("a/b")),
        ("https://github.com/a/b/tree/v1/x/y/", Place("a/b", "x/y", "v1")),
        ("https://github.com/a/b/blob/main/x/SKILL.md", Place("a/b", "x", "main")),
        ("a/b/x", Place("a/b", "x")),
        ("https://evil.example/a/b", None),
        ("a/b/../../x", None),
        ("a", None),
        ("a b/c", None),
    ],
)
def test_addresses_of_skills(text: str, place: Place | None) -> None:
    assert read_address(text) == place


# ------------------------------------------------------------------ people


def test_a_members_computer_is_their_own_and_the_team_shares_on_purpose(
    app: FastAPI, client: TestClient, hub: Hub, here: Working, github: GitHub, tmp_path_factory: Any
) -> None:
    _sync(hub)
    text = "https://github.com/example/skills/tree/main/skills/polish"
    shared = hub.call("POST", "/toolkit", status=201, json={"kind": "skill", "text": text, "share": True})
    assert shared["source"]["code"] == "team" and shared["on_device"] is False and shared["enabled_for"] == []
    server = {
        "kind": "mcp",
        "text": f"KEY={SECRET} {sys.executable} {FAKE}",
        "name": "team-mcp",
        "share": True,
    }
    hub.call("POST", "/toolkit", status=201, json=server)

    add_member(app, hub.workspace_id, "member@example.com", "member")
    login_as(client, "member@example.com")
    member_id = uuid.UUID(client.get("/api/auth/me").json()["id"])
    their_home = tmp_path_factory.mktemp("member")
    (their_home / ".claude").mkdir()
    laptop = hub.computer("Laptop", owner_id=member_id, embedded=False)
    working = Working(hub, laptop, their_home)
    try:
        params = {"device_id": str(laptop.id)}
        hub.call("POST", "/toolkit/sync", params=params)
        assert hub.call("GET", "/toolkit", params=params) == []  # the team's own were not given to them
        with hub.session() as session:
            sharing.give(session, hub.ws, member_id, ShareRef(kind="toolkit"), by=None)
        mine = {i["name"]: i for i in hub.call("GET", "/toolkit", params=params)}
        assert set(mine) == {"polish", "team-mcp"}  # nothing of the other computer
        body = {"provider": A, "enabled": True}
        put = hub.call("PUT", f"/toolkit/{mine['polish']['id']}/enabled", params=params, json=body)
        assert (
            put["enabled_for"] == [A]
            and put["id"] != mine["polish"]["id"]
            and put["source"]["code"] == "team"
        )
        assert (their_home / ".claude/skills/polish/SKILL.md").exists()
        hub.call("PUT", f"/toolkit/{mine['team-mcp']['id']}/enabled", params=params, json=body)
        assert json.loads((their_home / ".claude.json").read_text())["mcpServers"]["team-mcp"]["env"] == {
            "KEY": SECRET
        }
        assert not any(payload["with_secrets"] for payload in working.payloads)
        # The workspace's own entries are for admins to change.
        refused = hub.refused("DELETE", f"/toolkit/{mine['team-mcp']['id']}")
        assert refused["status"] == 403
        assert hub.refused("POST", "/toolkit", json=server)["status"] == 403
    finally:
        working.close()
    login_as(client, "member@example.com")
    add_member(app, hub.workspace_id, "other@example.com", "member")
    login_as(client, "other@example.com")
    assert hub.refused("GET", "/toolkit", params={"device_id": str(laptop.id)})["code"] == "device_private"
    assert hub.refused("GET", f"/toolkit/{put['id']}")["status"] == 403


def test_what_cc_switch_manages_is_not_changed_here(hub: Hub, here: Working) -> None:
    import sqlite3

    folder = here.home / ".cc-switch"
    folder.mkdir()
    with sqlite3.connect(folder / "cc-switch.db") as database:
        database.execute("CREATE TABLE mcp_servers (id TEXT)")
        database.execute("INSERT INTO mcp_servers VALUES ('docs')")
    _sync(hub)
    docs = _items(hub)["docs"]
    assert docs["source"]["code"] == "cc_switch" and docs["managed_by"]["text"] == "CC Switch"
    path = f"/toolkit/{docs['id']}"
    assert hub.refused("DELETE", path)["code"] == "toolkit_managed"
    assert hub.refused("PATCH", path, json={"description": "x"})["code"] == "toolkit_managed"
    assert hub.call("PUT", f"{path}/enabled", json={"provider": A, "enabled": False})["enabled_for"] == []


def test_only_known_servers_can_be_public(hub: Hub, here: Working) -> None:
    _sync(hub)
    review = _items(hub)["Review"]
    assert (
        hub.refused("PATCH", f"/toolkit/{review['id']}", json={"public": True})["code"]
        == "toolkit_public_unknown"
    )
    docs = _items(hub)["docs"]
    assert hub.call("PATCH", f"/toolkit/{docs['id']}", json={"public": True})["public"] is True
