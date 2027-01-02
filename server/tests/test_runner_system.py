"""The edges of the computer: shells, terminals, scripts, programs. For all three systems."""

import json
import plistlib
import shlex
import subprocess
from pathlib import Path

import pytest

from thingprism.core.child_env import child_env
from thingprism.integrations.providers.base import Homes, Machine, OpenMode, ToolFailed
from thingprism.integrations.providers.common.windows import quote_argument, shim_command
from thingprism.integrations.providers.registry import registry
from thingprism.runner.environments import browsers
from thingprism.runner.instances import scripts, shellpath, tools
from thingprism.runner.instances.env import compose
from thingprism.runner.instances.preparing import split_args
from thingprism.runner.screens import terminal as in_a_terminal
from thingprism.runner.terminals import ALL, available, choose
from thingprism.runner.this_computer import this_machine

HARD = [
    "two words",
    "quo'te",
    'dou"ble',
    "$HOME `id` $(id)",
    "a&b|c;d",
    "100%PATH%",
    "中文 文件夹",
    "back\\slash",
    "*",
    "",
]


def machine(system: str = "linux", home: Path = Path("/home/me"), **more) -> Machine:
    return Machine(system=system, home=home, **more)  # type: ignore[arg-type]


# ------------------------------------------------------------------ the environment


def test_the_environment_is_the_users_own_minus_what_misleads() -> None:
    inherited = {
        "PATH": "/bin", "EDITOR": "vi", "HTTPS_PROXY": "http://mine:1", "NODE_OPTIONS": "x",
        "CLAUDECODE": "1", "ANTHROPIC_BASE_URL": "http://other", "CLAUDE_CODE_OAUTH_TOKEN": "t",
        "CLAUDE_CODE_OAUTH_TOKEN_FILE": "f",
        "ELECTRON_RUN_AS_NODE": "1", "THINGPRISM_SECRET_KEY": "s", "CLAUDE_CONFIG_DIR": "/elsewhere",
    }  # fmt: skip
    claude = registry.get("claude")
    assert claude is not None
    homes = Homes(account=Path("/tp/a/1"), original=Path("/elsewhere"))
    env = compose(claude, homes, machine(environ=inherited))
    assert env == {
        "PATH": "/bin",
        "EDITOR": "vi",
        "HTTPS_PROXY": "http://mine:1",
        "CLAUDE_CONFIG_DIR": "/tp/a/1",
    }
    # With a proxy of its own the user's settings must not get in the way.
    env = compose(
        claude, homes, machine(environ=inherited), proxy_url="http://127.0.0.1:9", timezone="Asia/Tokyo"
    )
    assert env["HTTPS_PROXY"] == env["https_proxy"] == env["HTTP_PROXY"] == "http://127.0.0.1:9"
    assert env["NO_PROXY"] == "localhost,127.0.0.1,::1" and env["TZ"] == "Asia/Tokyo"


@pytest.mark.parametrize("system", ["macos", "linux", "windows"])
def test_no_program_learns_what_this_installation_is_locked_with(
    monkeypatch: pytest.MonkeyPatch, system: str
) -> None:
    """Also where the login shell does not answer, and on Windows, where it is not asked: there the
    environment of this very program is the start of every other one."""
    ours = {"THINGPRISM_SECRET_KEY": "s" * 32, "Thingprism_Database_Url": "postgresql://u:p@db/x"}
    monkeypatch.setattr(shellpath, "current_system", lambda: system)
    monkeypatch.setattr(shellpath, "_ask", lambda *_: None)
    there = this_machine({"PATH": "/bin", "EDITOR": "vi", "LOCALAPPDATA": "C:\\x", **ours}).environ
    assert there["PATH"] == "/bin" and there["EDITOR"] == "vi"
    assert not set(ours) & set(there)

    monkeypatch.setenv("THINGPRISM_SECRET_KEY", "s" * 32)
    monkeypatch.setenv("MINE", "1")
    assert child_env()["MINE"] == "1" and "THINGPRISM_SECRET_KEY" not in child_env()


def test_the_users_own_directory_keeps_its_exact_spelling() -> None:
    claude = registry.get("claude")
    assert claude is not None and claude.isolation is not None
    chosen = "/Volumes/数据/../数据/.claude/"
    computer = machine(environ={"CLAUDE_CONFIG_DIR": chosen})
    assert compose(claude, Homes(account=None, original=Path(chosen)), computer) == {
        "CLAUDE_CONFIG_DIR": chosen
    }


def test_what_the_login_shell_says(tmp_path: Path) -> None:
    shell = tmp_path / "shell"
    shell.write_text(
        "#!/bin/sh\necho 'Welcome! PATH=/wrong'\nexport PATH=/from/the/profile:/usr/bin:/bin A='two\nlines'\n"
        'while [ "$1" != -c ]; do shift; done\n/bin/sh -c "$2"\necho bye\n'
    )
    shell.chmod(0o755)
    base = {"SHELL": str(shell), "SECRET_OF_THIS_PROCESS": "x", "DISPLAY": ":0"}
    found = shellpath.login_environment(tmp_path, base, "linux")
    assert found["PATH"].startswith("/from/the/profile") and found["A"] == "two\nlines"
    assert found["HOME"] == str(tmp_path) and found["DISPLAY"] == ":0"
    assert "SECRET_OF_THIS_PROCESS" not in found


@pytest.mark.parametrize("body", ["exit 1", "sleep 60", "read answer; echo $answer"])
def test_a_shell_that_does_not_answer_holds_nothing_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str
) -> None:
    monkeypatch.setattr(shellpath, "SHELL_SECONDS", 0.5)
    shell = tmp_path / "shell"
    shell.write_text(f"#!/bin/sh\n{body}\n")
    shell.chmod(0o755)
    base = {"SHELL": str(shell), "PATH": "/usr/bin"}
    assert shellpath.login_environment(tmp_path, base, "linux") == base


# ------------------------------------------------------------------ programs


def program(path: Path, says: str = "codex-cli 1.2.3") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho '{says}'\n")
    path.chmod(0o755)
    return path


def test_programs_are_found_beyond_the_path(tmp_path: Path) -> None:
    old = program(tmp_path / ".nvm/versions/node/v20.1.0/bin/codex")
    new = program(tmp_path / ".nvm/versions/node/v24.2.0/bin/codex")
    mine = program(tmp_path / "我的 tools/codex")
    computer = machine(home=tmp_path, environ={"PATH": str(mine.parent)})
    assert list(shellpath.candidates("codex", computer)) == [mine, new, old]
    codex = registry.get("codex")
    assert codex is not None
    (found,) = tools.scan([codex], computer, {})
    assert (found.path, found.version, found.mode) == (str(mine), "1.2.3", "cli")


def test_a_chosen_program_is_checked(tmp_path: Path) -> None:
    codex = registry.get("codex")
    assert codex is not None
    computer = machine(home=tmp_path)
    right, wrong = program(tmp_path / "x/codex-beta"), program(tmp_path / "x/other", says="vim 9.1")
    assert tools.locate(codex, OpenMode.CLI, computer, str(right)) == right
    assert tools.check(codex, OpenMode.CLI, wrong, computer).code == "tool_path_invalid"  # type: ignore[union-attr]
    assert tools.check(codex, OpenMode.CLI, tmp_path / "no", computer).code == "tool_path_missing"  # type: ignore[union-attr]
    with pytest.raises(ToolFailed) as caught:
        tools.locate(codex, OpenMode.CLI, computer, str(wrong))
    assert caught.value.reason.code == "tool_not_found"


def test_a_desktop_app_brings_its_own_command(tmp_path: Path) -> None:
    codex = registry.get("codex")
    assert codex is not None
    app = tmp_path / "Applications/Codex.app"
    inside = program(app / "Contents/Resources/codex")
    computer = machine("macos", tmp_path, app_dirs=(tmp_path / "Applications",))
    assert tools.locate(codex, OpenMode.DESKTOP, computer) == app
    assert tools.asker(codex, computer, app, OpenMode.DESKTOP) == inside
    assert tools.locate(codex, OpenMode.CLI, computer) == inside


def bundle(path: Path, identifier: str, inside: str | None = None) -> Path:
    """An app as macOS has it: a folder that says what it is."""
    (path / "Contents").mkdir(parents=True)
    about = {"CFBundleIdentifier": identifier, "CFBundleShortVersionString": "26.1218.102019"}
    (path / "Contents/Info.plist").write_bytes(plistlib.dumps(about))
    if inside:
        program(path / inside)
    return path


CHATS_ONLY = "com.openai.chat"
"""The older app that is called ChatGPT as well and knows nothing of Codex."""
NEW, OLD = "Contents/Resources/codex-cli/bin/codex", "Contents/Resources/codex"


@pytest.mark.parametrize(
    ("there", "expected"),
    [
        ({"ChatGPT.app": "com.openai.codex"}, "ChatGPT.app"),
        ({"Codex.app": "com.openai.codex"}, "Codex.app"),
        ({"Codex.app": "com.openai.codex", "ChatGPT.app": "com.openai.codex"}, "ChatGPT.app"),
        ({"Codex.app": "com.openai.codex", "ChatGPT.app": CHATS_ONLY}, "Codex.app"),
        ({"ChatGPT.app": CHATS_ONLY}, None),
    ],
)
def test_the_renamed_app_is_found_and_not_taken_for_another(
    tmp_path: Path, there: dict[str, str], expected: str | None
) -> None:
    codex = registry.get("codex")
    assert codex is not None
    folder = tmp_path / "Applications"
    for name, identifier in there.items():
        bundle(folder / name, identifier, NEW if name == "ChatGPT.app" else OLD)
    computer = machine("macos", tmp_path, app_dirs=(folder,))
    if expected is None:
        with pytest.raises(ToolFailed) as caught:
            tools.locate(codex, OpenMode.DESKTOP, computer)
        why = caught.value.reason
        assert (why.code, why.params) == ("tool_not_found", {"tool": "ChatGPT"})
        assert tools.check(codex, OpenMode.DESKTOP, folder / "ChatGPT.app", computer) is not None
        assert tools.scan([codex], computer, {}) == []
        return
    found = {t.mode: t for t in tools.scan([codex], computer, {})}
    app = folder / expected
    assert (found[OpenMode.DESKTOP].path, found[OpenMode.DESKTOP].version) == (str(app), "26.1218.102019")
    inside = found[OpenMode.CLI]
    assert Path(inside.path) == app / (NEW if expected == "ChatGPT.app" else OLD)
    assert (inside.version, inside.installed_by) == ("1.2.3", "app")


def test_the_name_an_app_has_by_itself_is_told() -> None:
    codex, claude = registry.get("codex"), registry.get("claude")
    assert codex is not None and claude is not None
    assert (codex.describe().desktop_name, claude.describe().desktop_name) == ("ChatGPT", "")


# ------------------------------------------------------------------ scripts


def files(folder: Path, system: str) -> scripts.Files:
    return scripts.Files.of(folder, "run", system)  # type: ignore[arg-type]


def run(script: Path) -> None:
    subprocess.run(["/bin/sh", str(script)], stdin=subprocess.DEVNULL, capture_output=True, check=False)  # noqa: S603


def test_a_script_hands_over_every_character(tmp_path: Path) -> None:
    folder = tmp_path / "工作 $dir & 'x'"
    folder.mkdir()
    shown = tmp_path / "shown"
    tool = tmp_path / "to'ol"
    tool.write_text(
        f'#!/bin/sh\nprintf "%s\\0" "$PWD" "$VALUE" "$$" "$@" > {shlex.quote(str(shown))}\nexit 7\n'
    )
    tool.chmod(0o755)
    written = files(tmp_path, "linux")
    value = "a'b\"c$d\nnext line"
    env = {"VALUE": value, "PATH": "/bin:/usr/bin", "BASH_FUNC_x%%": "() { :; }", "TERM": "wrong"}
    scripts.write(
        written, system="linux", title="ti'tle\x07$(id)", program=tool, args=HARD, env=env, working_dir=folder
    )
    assert written.inner.stat().st_mode & 0o777 == 0o600 and written.script.stat().st_mode & 0o777 == 0o700
    assert value.split("\n")[0].split("'")[0] not in written.script.read_text().replace("Written", "")[:200]
    run(written.script)
    found = shown.read_text().split("\0")[:-1]
    assert found[:2] == [str(folder), value] and found[3:] == HARD
    assert scripts.read_pid(written) == int(found[2]) and scripts.read_exit(written) == "7"
    assert not written.inner.exists(), "it held the environment and removes itself"


def test_a_missing_folder_is_told(tmp_path: Path) -> None:
    written = files(tmp_path, "linux")
    scripts.write(
        written,
        system="linux",
        title="x",
        program=Path("/bin/true"),
        args=[],
        env={},
        working_dir=tmp_path / "no",
    )
    run(written.script)
    assert scripts.read_exit(written) == "folder" and scripts.read_pid(written) is None


def test_on_windows_values_are_data_and_not_script(tmp_path: Path) -> None:
    written = files(tmp_path, "windows")
    scripts.write(
        written, system="windows", title="t", program=Path("C:/x/codex.cmd"), args=HARD,
        env={"KEY": "$(evil)'"}, working_dir=tmp_path,
    )  # fmt: skip
    script = written.script.read_text(encoding="utf-8-sig")
    assert "evil" not in script and "two words" not in script
    plan = json.loads(written.inner.read_text())
    assert plan["env"] == {"KEY": "$(evil)'"} and plan["program"] == "cmd.exe"
    assert plan["arguments"].startswith('/d /s /c "')


def test_what_is_installed_for_everybody_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Python gives the names of variables in capitals there, and ``ProgramFiles`` was looked for in vain."""
    monkeypatch.setattr(shellpath, "current_system", lambda: "windows")
    everybody, before = tmp_path / "Program Files", tmp_path / "Program Files (x86)"
    edge = before / "Microsoft/Edge/Application/msedge.exe"
    node = everybody / "nodejs/npm.cmd"
    for program in (edge, node):
        program.parent.mkdir(parents=True)
        program.touch()
    names = {"ProgramFiles": str(everybody), "ProgramFiles(x86)": str(before), "LocalAppData": str(tmp_path)}
    machine = this_machine({name.upper(): value for name, value in names.items()} | {"PATH": "C:/none"})
    assert everybody in machine.app_dirs
    found = browsers.find(machine)
    assert found is not None and found.program == edge
    assert machine.find_command("npm") == node


def test_windows_quoting() -> None:
    assert quote_argument('say "hi"\\') == '"say \\"hi\\"\\\\"'
    line = shim_command(Path("C:/Program Files/x.cmd"), ["R&D 100%", 'a"b'])
    # Nothing the command processor would act on is left without its escape.
    unescaped = line.replace("^^", "").replace("^&", "").replace("^%", "")
    assert "&" not in unescaped and "%" not in unescaped
    with pytest.raises(ValueError, match="line breaks"):
        shim_command(Path("x.cmd"), ["a\nb"])


@pytest.mark.parametrize(
    ("system", "text", "words"),
    [
        ("linux", "--model 'gpt 5' -v", ("--model", "gpt 5", "-v")),
        ("windows", r'--dir "C:\My Files" C:\x', ("--dir", r"C:\My Files", r"C:\x")),
        ("linux", "", ()),
    ],
)
def test_start_arguments_become_words(system: str, text: str, words: tuple[str, ...]) -> None:
    assert split_args(text, machine(system)) == words


# ------------------------------------------------------------------ terminals


def test_every_terminal_gets_the_script_as_one_piece(tmp_path: Path) -> None:
    script = Path('/here/it\'s $a "run" & 中文.command')
    everything = {
        "macos": machine("macos", app_dirs=(tmp_path,)),
        "linux": machine(
            "linux", environ={"WSL_DISTRO_NAME": "Ubuntu"}, find_command=lambda n: Path("/usr/bin") / n
        ),
        "windows": machine("windows", find_command=lambda n: Path("C:/") / n),
    }
    for system, computer in everything.items():
        for terminal in ALL[system]:  # type: ignore[index]
            command = terminal.command(script, computer)
            assert all(isinstance(word, str) for word in command), terminal.id
            joined = " ".join(command)
            for text in ("/here/it", "中文.command"):
                assert text in joined, terminal.id
            if str(script) not in command and system != "windows":
                # Inside a text for ``sh``: the shell must read exactly the path again.
                part = (
                    joined[joined.index("sh '") :].replace('\\"', '"').replace("\\\\", "\\").split('"\n')[0]
                )
                assert shlex.split(part)[1].rstrip('"') == str(script), terminal.id


def test_the_first_terminal_there_is_used_and_a_removed_one_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer = machine(find_command=lambda n: Path("/usr/bin") / n if n in ("konsole", "xterm") else None)
    assert [t.id for t in available(computer)] == ["konsole", "xterm", "thingprism"]
    assert choose(computer, "xterm").id == "xterm" and choose(computer, "kitty").id == "konsole"
    # Without any there is still our own; only where that does not work is there none at all.
    assert choose(machine(), None).id == "thingprism"
    assert [t.id for t in available(machine("macos", app_dirs=(tmp_path,)))] == ["terminal", "thingprism"]
    monkeypatch.setattr(in_a_terminal, "available", lambda: False)
    with pytest.raises(ToolFailed) as caught:
        choose(machine(), None)
    assert caught.value.reason.code == "no_terminal"
