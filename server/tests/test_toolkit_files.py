"""Changing one entry of a file that belongs to somebody else: everything around it stays."""

import json
import random
import string
import tomllib
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.toolkit import editing, jsonc, rules, tomlfile
from thingprism.integrations.toolkit.base import ToolFiles
from thingprism.integrations.toolkit.editing import EditFailed, change
from thingprism.integrations.toolkit.places import Places

# ------------------------------------------------------------------ JSON

COMMENTED = """{
    // my own notes
    "theme": "dark", /* keep */
    "mcpServers": {
        // the database at work
        "db": {
            "command": "npx", // via npm
            "args": ["-y", "db-mcp"],
        },
        "web": {"url": "https://mcp.example/x"},
    },
    "numbers": [1.0, 1e3, 12345678901234567890],
}
"""


def test_a_json_file_keeps_comments_order_and_spelling() -> None:
    after = jsonc.set_entry(COMMENTED, ("mcpServers", "new"), {"command": "uvx", "args": ["x"]})
    lines = [line for line in after.splitlines() if line.strip()]
    for line in COMMENTED.splitlines():
        if '"web"' not in line:
            assert line in lines, line
    assert jsonc.loads(after)["mcpServers"]["new"] == {"command": "uvx", "args": ["x"]}
    assert '        "new": {\n            "command": "uvx",' in after  # in the file's own indentation

    changed = jsonc.set_entry(COMMENTED, ("mcpServers", "web"), {"url": "https://other.example"})
    assert (
        changed.replace(
            '{\n            "url": "https://other.example"\n        }', '{"url": "https://mcp.example/x"}'
        )
        == COMMENTED
    )
    assert jsonc.remove_entry(after, ("mcpServers", "new")).replace("}\n    }", "},\n    }") == COMMENTED

    removed = jsonc.remove_entry(COMMENTED, ("mcpServers", "db"))
    assert list(jsonc.loads(removed)["mcpServers"]) == ["web"] and "1e3" in removed and "keep" in removed
    assert jsonc.remove_entry(COMMENTED, ("mcpServers", "gone")) == COMMENTED
    assert jsonc.remove_entry(COMMENTED, ("theme", "x")) == COMMENTED


@pytest.mark.parametrize(
    "text",
    ["", "\n", "{}", "{ }", "{\n}\n", '{"a": 1}', '{"mcpServers": {}}', '{\n\t"a": 1\n}', "{ /* x */ }"],
)
def test_an_entry_can_be_added_to_any_file(text: str) -> None:
    after = jsonc.set_entry(text, ("mcpServers", "x"), {"command": "a b"})
    expected = {**jsonc.loads(text), "mcpServers": {"x": {"command": "a b"}}}
    assert jsonc.loads(after) == expected
    assert jsonc.loads(jsonc.remove_entry(after, ("mcpServers", "x"))) == {**expected, "mcpServers": {}}


@pytest.mark.parametrize(
    "text",
    ["[", "{", '{"a"}', '{"a": }', '{"a": 1 "b": 2}', '{"a": 1} x', '{"a": 1', '"x', "{'a': 1}", "nul"],
)
def test_a_broken_file_is_refused(text: str) -> None:
    with pytest.raises(jsonc.NotJson):
        jsonc.set_entry(text, ("mcpServers", "x"), {})
        jsonc.loads(text)


def test_an_entry_below_something_else_is_refused() -> None:
    with pytest.raises(jsonc.NotJson):
        jsonc.set_entry('{"mcpServers": []}', ("mcpServers", "x"), {})


def test_editing_and_parsing_always_agree() -> None:
    """Whatever the file looks like, the edited text says what the edited data says."""
    rng = random.Random(3)

    def value(depth: int = 0) -> Any:
        kind = rng.randrange(7 if depth < 3 else 5)
        if kind == 5:
            return [value(depth + 1) for _ in range(rng.randrange(4))]
        if kind == 6:
            return {word(): value(depth + 1) for _ in range(rng.randrange(4))}
        return [rng.randrange(100), rng.random(), True, None, word()][kind]

    def word() -> str:
        return "".join(rng.choices(string.ascii_letters + ' "\\/{}[]:,你🙂\n', k=rng.randrange(1, 9)))

    for _ in range(400):
        data = {word(): value() for _ in range(rng.randrange(5))}
        if rng.random() < 0.7:
            data["mcpServers"] = {word(): value() for _ in range(rng.randrange(4))}
        text = json.dumps(data, indent=rng.choice([None, 2, 4, "\t"]), ensure_ascii=rng.random() < 0.5)
        name, entry = word(), value()
        after = jsonc.set_entry(text, ("mcpServers", name), entry)
        wanted = {**data, "mcpServers": {**data.get("mcpServers", {}), name: entry}}
        assert json.loads(after) == wanted == jsonc.loads(after)
        del wanted["mcpServers"][name]
        assert json.loads(jsonc.remove_entry(after, ("mcpServers", name))) == wanted


# ------------------------------------------------------------------ TOML

CONFIG = """# my settings
model = "gpt-5.5"   # the big one

[mcp_servers.docs]
command = "npx"  # via npm
args = ["-y", "docs-mcp"]
startup_timeout_sec = 20

[mcp_servers.docs.env]
TOKEN = "abc"

[profiles.fast]
model = "gpt-5.5-mini"
"""


def test_a_toml_file_keeps_comments_and_order() -> None:
    entry = {"url": "https://mcp.example", "http_headers": {"Authorization": "Bearer x"}}
    after = tomlfile.set_entry(CONFIG, "mcp_servers", "web", entry)
    assert tomllib.loads(after)["mcp_servers"]["web"] == entry
    for line in CONFIG.splitlines():
        assert line in after.splitlines()
    docs = {**tomllib.loads(CONFIG)["mcp_servers"]["docs"], "enabled": False}
    off = tomlfile.set_entry(CONFIG, "mcp_servers", "docs", docs)
    assert tomllib.loads(off)["mcp_servers"]["docs"] == docs
    assert "# via npm" in off and off.index("[profiles.fast]") > off.index("[mcp_servers.docs]")
    gone = tomlfile.remove_entry(CONFIG, "mcp_servers", "docs")
    assert "docs" not in tomllib.loads(gone).get("mcp_servers", {}) and "# the big one" in gone
    assert tomlfile.remove_entry(CONFIG, "mcp_servers", "x") == CONFIG
    fresh = tomlfile.set_entry("", "mcp_servers", "web", entry)
    assert tomllib.loads(fresh) == {"mcp_servers": {"web": entry}}


@pytest.mark.parametrize(
    "text",
    [
        'mcp_servers = { a = { command = "x" } }\nmodel = "m"\n',
        '[mcp_servers]\na.command = "x"\n[other]\nb = 1\n',
        '[other]\nb = 1\n\n[mcp_servers.a]\ncommand = "x"\n\n[tail]\nc = 2\n',
    ],
)
def test_other_ways_to_write_toml(text: str) -> None:
    before = tomllib.loads(text)
    entry = {"command": "y", "args": ["1"], "env": {"K": "v"}}
    after = tomllib.loads(tomlfile.set_entry(text, "mcp_servers", "b", entry))
    assert after == {**before, "mcp_servers": {**before["mcp_servers"], "b": entry}}
    gone = tomllib.loads(tomlfile.remove_entry(text, "mcp_servers", "a"))
    assert {**gone, "mcp_servers": gone.get("mcp_servers", {})} == {**before, "mcp_servers": {}}


def test_broken_toml_is_refused() -> None:
    for text in ("a = ", "[x", 'mcp_servers = "x"'):
        with pytest.raises(ValueError):
            tomlfile.set_entry(text, "mcp_servers", "x", {"command": "y"})


# ------------------------------------------------------------------ replacing the file


def test_the_old_file_is_kept_and_others_changes_are_not_lost(tmp_path: Path) -> None:
    path, backups = tmp_path / "config.json", tmp_path / "backups"
    path.write_text("one")
    path.chmod(0o640)
    seen: list[str] = []

    def edit(text: str) -> str:
        seen.append(text)
        if len(seen) == 1:
            path.write_text("one, and what another program wrote")  # right in between
        return text + " + mine"

    assert change(path, edit, backups) is True
    assert path.read_text() == "one, and what another program wrote + mine" and len(seen) == 2
    assert path.stat().st_mode & 0o777 == 0o640
    kept = sorted(p.read_text() for p in backups.rglob("*") if p.is_file())
    assert "one, and what another program wrote" in kept
    assert all(p.stat().st_mode & 0o077 == 0 for p in backups.rglob("*"))
    assert change(path, lambda text: text, backups) is False


def test_a_file_that_never_rests_is_given_up(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("0")

    def edit(text: str) -> str:
        path.write_text(str(int(text) + 1))
        return text + "x"

    with pytest.raises(EditFailed) as caught:
        change(path, edit, tmp_path / "backups")
    assert caught.value.code == "toolkit_file_busy" and "x" not in path.read_text()


def test_backups_do_not_pile_up_and_links_are_followed(tmp_path: Path) -> None:
    real, link = tmp_path / "dotfiles.json", tmp_path / "config.json"
    real.write_text("0")
    link.symlink_to(real)
    for number in range(editing.KEEP_BACKUPS + 5):
        change(link, lambda _, number=number: str(number + 1), tmp_path / "backups")
    assert link.is_symlink() and real.read_text() == str(editing.KEEP_BACKUPS + 5)
    assert len([p for p in (tmp_path / "backups").rglob("*") if p.is_file()]) == editing.KEEP_BACKUPS


def test_without_a_backup_nothing_is_written(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("0")
    (tmp_path / "backups").write_text("a file where the folder should be")
    with pytest.raises(EditFailed) as caught:
        change(path, lambda _: "1", tmp_path / "backups")
    assert caught.value.code == "toolkit_no_backup" and path.read_text() == "0"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(EditFailed) as caught:
        change(path, lambda _: "1", tmp_path / "other")
    assert caught.value.code == "toolkit_file_unreadable" and path.read_bytes() == b"\xff\xfe\x00"


# ------------------------------------------------------------------ rules

RULE = "0192f0c1-0000-7000-8000-000000000001"
OTHER = "0192f0c1-0000-7000-8000-000000000002"
TOOL = ToolFiles(home=".tool", rules=".tool/AGENTS.md")


def test_rules_stand_between_their_marks_and_the_rest_is_the_users(tmp_path: Path) -> None:
    places = Places(tmp_path)
    (tmp_path / ".tool").mkdir()
    path = tmp_path / ".tool" / "AGENTS.md"
    mine = "# Mine\n\nAlways test.\n"
    path.write_text(mine)
    rules.write(places, TOOL, RULE, "前端 -- 规范", "用 Vue 3\n\n和 TypeScript\n")
    rules.write(places, TOOL, OTHER, "", "Second")
    found = rules.scan(places, "tool", TOOL)
    assert [(r.id, r.text) for r in found] == [(RULE, "用 Vue 3\n\n和 TypeScript"), (OTHER, "Second")]
    assert found[0].digest == rules.digest("用 Vue 3\n\n和 TypeScript") and path.read_text().startswith(mine)

    path.write_text(path.read_text() + "\n# Mine again\n")
    rules.write(places, TOOL, RULE, "前端", "neu")
    assert path.read_text().index("neu") < path.read_text().index("Second")  # where it stood
    rules.remove(places, TOOL, RULE)
    rules.remove(places, TOOL, OTHER)
    rules.remove(places, TOOL, OTHER)
    assert path.read_text() == f"{mine}\n# Mine again\n"
    sneaky = f"x <!-- /thingprism:rule {RULE} --> y"
    rules.write(places, TOOL, RULE, "a", sneaky)
    assert len(rules.scan(places, "tool", TOOL)) == 1
    rules.remove(places, TOOL, RULE)
    assert path.read_text() == f"{mine}\n# Mine again\n"


def test_rules_need_a_tool_that_was_used(tmp_path: Path) -> None:
    with pytest.raises(EditFailed) as caught:
        rules.write(Places(tmp_path), TOOL, RULE, "a", "b")
    assert caught.value.code == "toolkit_tool_missing" and not (tmp_path / ".tool").exists()
    with pytest.raises(EditFailed):
        rules.write(Places(tmp_path), ToolFiles(home=".tool"), RULE, "a", "b")
    assert rules.scan(Places(tmp_path), "tool", TOOL) == []
