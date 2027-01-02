"""Apps from the Microsoft Store: found, and started with what belongs to the window. What Windows itself does
with that was tried on Windows 11; here it is what we ask of it."""

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import Machine, OpenMode, StoreApp, ToolFailed
from thingprism.integrations.providers.registry import registry
from thingprism.runner.instances import opening, scripts, store, tools

FOLDER = "Maker.Example_26.1002.7124.0_x64__2p2nqsd0c76g0"
APP = StoreApp("Maker.Example", ("app\\New.exe", "app\\Old.exe"))


@pytest.fixture(autouse=True)
def _forgotten() -> None:
    store._known.clear()


@pytest.fixture
def package(tmp_path: Path) -> Path:
    folder = tmp_path / "WindowsApps" / FOLDER
    (folder / "app" / "resources").mkdir(parents=True)
    (folder / "app" / "Old.exe").touch()
    (folder / "app" / "resources" / "codex.exe").touch()
    return folder


def test_the_folder_says_which_app_it_is(package: Path) -> None:
    found = store.package_of(package / "app" / "Old.exe")
    assert found == store.Package("Maker.Example", "26.1002.7124.0", "Maker.Example_2p2nqsd0c76g0")
    for usual in ("C:/Users/me/AppData/Local/Programs/Codex/Codex.exe", "/Applications/Codex.app", "a_1.0_b"):
        assert store.package_of(Path(usual)) is None


def test_windows_is_asked_once_for_a_while(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def ask(command: str) -> str:
        asked.append(command)
        return f"{package}\r\n"

    assert store.program_of(APP, ask) == package / "app" / "Old.exe"
    (package / "app" / "New.exe").touch()  # the app was renamed
    assert store.program_of(APP, ask) == package / "app" / "New.exe" and len(asked) == 1
    monkeypatch.setattr(store, "KNOWN_SECONDS", -1.0)
    store.program_of(APP, ask)
    assert len(asked) == 2 and "-Name 'Maker.Example'" in asked[0]
    assert store.installed(StoreApp("x'; evil"), ask) is None and len(asked) == 2


@pytest.mark.parametrize("said", [None, "", "  \r\n"])
def test_one_that_is_not_installed(said: str | None) -> None:
    assert store.installed(APP, lambda _: said) is None and store.program_of(APP, lambda _: said) is None


def windows(home: Path) -> Machine:
    return Machine(system="windows", home=home, environ={"LOCALAPPDATA": str(home / "local")})


def test_it_is_a_tool_like_any_other(package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    codex = registry.get("codex")
    assert codex is not None and codex.desktop is not None and codex.desktop.windows_store is not None
    desktop = dataclasses.replace(codex.desktop, windows_store=APP)
    mine = dataclasses.replace(codex, desktop=desktop)
    monkeypatch.setattr(store, "_ask", lambda _: str(package))
    machine = windows(tmp_path)
    program = tools.locate(mine, OpenMode.DESKTOP, machine)
    assert program == package / "app" / "Old.exe"
    [found] = [f for f in tools.scan([mine], machine, {}, lambda *_: None) if f.mode is OpenMode.DESKTOP]
    assert (found.path, found.version) == (str(program), "26.1002.7124.0")
    # The command line tool in there runs only as part of the app.
    assert tools.asker(mine, machine, program, OpenMode.DESKTOP) is None
    with pytest.raises(ToolFailed) as refused:
        tools.locate(mine, OpenMode.CLI, machine)
    assert refused.value.reason is not None and refused.value.reason.code == "tool_not_found"


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_one_that_was_not_tried_says_so(
    package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    provider = registry.get(tool)
    assert provider is not None
    monkeypatch.setattr(store, "_ask", lambda _: str(package))
    with pytest.raises(ToolFailed) as refused:
        tools.locate(provider, OpenMode.DESKTOP, windows(tmp_path))
    assert refused.value.reason is not None and refused.value.reason.code == "tool_store_only"


HARD = "C:\\Users\\小楠 O'Neil\\a b\\"


def test_the_app_gets_its_environment_and_its_arguments(
    package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program, run = package / "app" / "Old.exe", tmp_path / "run"
    run.mkdir()
    window = opening.Window(
        run_id="r1", title="t", program=program, args=[f"--user-data-dir={HARD}"],
        env={"CODEX_HOME": HARD, "KEY": "$(evil)'"}, working_dir=tmp_path,
    )  # fmt: skip
    seen: dict[str, object] = {}

    def hand_over(words: Sequence[str]) -> bool:
        files = scripts.Files.of(run, "r1", "windows")
        seen["words"], seen["plan"] = list(words), json.loads(files.inner.read_text(encoding="utf-8"))
        seen["script"] = files.script.read_text(encoding="utf-8-sig")
        files.pid.write_text("77")
        return True

    monkeypatch.setattr(store, "hand_over", hand_over)
    found = opening.ProcessId(pid=77, started=1.0)
    monkeypatch.setattr(opening.processes, "find_by_argument", lambda _: [])
    monkeypatch.setattr(opening.processes, "identify", lambda pid: found if pid == 77 else None)
    monkeypatch.setattr(opening.processes, "state", lambda _: opening.processes.Known.RUNNING)
    monkeypatch.setattr(opening.processes, "is_quiet", lambda _: True)
    started = opening.app(
        window, windows(tmp_path), {}, f"--user-data-dir={HARD}", settle=0, store_app=APP, folder=run
    )
    assert started == found and not list(run.iterdir()), "nothing of it stays"
    plan = seen["plan"]
    assert isinstance(plan, dict) and plan["env"] == {"CODEX_HOME": HARD, "KEY": "$(evil)'"}
    assert plan["program"] == str(program)
    assert plan["arguments"] == f'"--user-data-dir={HARD}\\"', "the last sign does not open the quote again"
    assert "evil" not in str(seen["script"]) and "小楠" not in str(seen["script"])
    words = seen["words"]
    assert isinstance(words, list) and words[0] == "powershell.exe"
    assert "-PackageFamilyName 'Maker.Example_2p2nqsd0c76g0' -AppId 'App'" in words[-1]
    assert words[-1].endswith("-PreventBreakaway")


def test_when_windows_refuses(package: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    window = opening.Window(
        run_id="r1", title="t", program=package / "app" / "Old.exe", args=[], env={}, working_dir=tmp_path
    )
    monkeypatch.setattr(store, "hand_over", lambda _: False)
    with pytest.raises(ToolFailed) as refused:
        opening.app(window, windows(tmp_path), {}, None, store_app=APP, folder=tmp_path)
    assert refused.value.reason is not None and refused.value.reason.code == "tool_not_started"
    assert not list(tmp_path.glob("r1*"))


def test_where_it_has_its_data(package: Path) -> None:
    found = store.package_of(package / "app" / "Old.exe")
    assert found is not None
    there = "%LOCALAPPDATA%\\Packages\\Maker.Example_2p2nqsd0c76g0\\LocalCache\\Roaming\\Codex"
    assert store.own_data(found, "%APPDATA%\\Codex") == there
