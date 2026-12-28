"""Folders of temporary windows: private, found again, moved as a whole, and never too much deleted."""

import os
import shutil
import stat
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import ToolFailed
from thingprism.runner.instances import temporary
from thingprism.runner.instances.profiles import OWN, Profiles
from thingprism.runner.instances.temporary import TemporaryFolders

ID = uuid.UUID("01a2b7cf-1b5a-744a-8a92-86e64661221f")


class Place:
    def __init__(self, root: Path) -> None:
        self.home = root / '我的 Mac\'s $HOME & 100% "x"'
        self.home.mkdir()
        self.open = False
        self.folders = TemporaryFolders(Profiles(root / "tp"), lambda _path: self.open)

    def made(self) -> Path:
        work = self.folders.get(ID, "codex")
        (work / "代码 & x.py").write_text("print(1)")
        return work


@pytest.fixture
def place(tmp_path: Path) -> Place:
    return Place(tmp_path)


def code(call: Callable[[], object]) -> str:
    with pytest.raises(ToolFailed) as caught:
        call()
    return caught.value.reason.code


def other_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    """The first move fails the way it does between two disks; the renaming at the end works."""
    real = os.rename

    def rename(source: Path, target: Path) -> None:
        if Path(source).name == temporary.WORK:
            raise OSError(18, "Invalid cross-device link")
        real(source, target)

    monkeypatch.setattr(temporary.os, "rename", rename)


def test_it_is_private_and_found_again(place: Place) -> None:
    work = place.made()
    assert stat.S_IMODE(work.stat().st_mode) == 0o700
    assert stat.S_IMODE(work.parent.stat().st_mode) == 0o700
    assert place.folders.get(ID, "codex") == work == place.folders.find(ID)
    assert not (work / OWN).exists(), "the tool does not see our note"
    assert place.folders.find(uuid.uuid4()) is None


@pytest.mark.parametrize("disks", ["one", "two"])
def test_keeping_moves_everything_and_leaves_nothing(
    place: Place, disks: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = place.made()
    (work / "link").symlink_to("/etc/hosts")
    if disks == "two":
        other_disk(monkeypatch)
    kept = place.folders.keep(ID, "~/保留 下来", place.home)
    assert kept == place.home / "保留 下来"
    assert sorted(p.name for p in kept.iterdir()) == ["link", "代码 & x.py"] and (kept / "link").is_symlink()
    assert [p.name for p in place.home.iterdir()] == ["保留 下来"], "no half copy lies about"
    assert not work.parent.exists() and place.folders.find(ID) is None
    assert code(lambda: place.folders.keep(ID, "~/again", place.home)) == "temporary_gone"


def test_an_open_window_comes_along_or_has_to_be_closed_first(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = place.made()
    place.open = True
    other_disk(monkeypatch)
    assert code(lambda: place.folders.keep(ID, "~/x", place.home)) == "keep_close_first"
    assert work.is_dir() and not (place.home / "x").exists()
    monkeypatch.undo()
    assert place.folders.keep(ID, "~/x", place.home).is_dir()


def test_where_it_cannot_go(place: Place) -> None:
    work = place.made()
    (place.home / "taken").mkdir()
    (place.home / "dangling").symlink_to("nowhere")
    keep = place.folders.keep
    for name in ("taken", "dangling"):
        assert code(lambda name=name: keep(ID, f"~/{name}", place.home)) == "keep_exists"
    for bad in ("relative", "~/../x", "~root", "", str(place.folders.profiles.root / "x")):
        assert code(lambda bad=bad: keep(ID, bad, place.home)) == "keep_bad_path", bad
    assert code(lambda: keep(ID, "~/no/such", place.home)) == "keep_no_parent"
    assert (work / "代码 & x.py").exists()


def test_a_folder_that_appears_meanwhile_is_not_touched(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between looking and moving somebody makes the target. What is in there is theirs."""
    work = place.made()
    other_disk(monkeypatch)
    real = shutil.copytree

    def slow(source: Path, target: Path, symlinks: bool = False) -> None:
        real(source, target, symlinks=symlinks)
        (place.home / "x").mkdir()
        (place.home / "x" / "mine.txt").write_text("mine")

    monkeypatch.setattr(temporary.shutil, "copytree", slow)
    assert code(lambda: place.folders.keep(ID, "~/x", place.home)) == "keep_failed"
    assert [p.name for p in place.home.iterdir()] == ["x"]
    assert (place.home / "x" / "mine.txt").read_text() == "mine" and work.is_dir()


def test_removing_stops_at_links_and_at_open_windows(place: Place, tmp_path: Path) -> None:
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "photo.jpg").write_text("x")
    work = place.made()
    (work / "to-precious").symlink_to(precious)
    place.open = True
    assert code(lambda: place.folders.remove(ID)) == "temporary_open" and work.is_dir()
    place.open = False
    assert place.folders.remove(ID) and not work.parent.exists()
    assert (precious / "photo.jpg").exists()
    assert place.folders.remove(ID) is False
