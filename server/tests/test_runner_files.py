"""Directories of accounts, what they share, and what is never touched."""

import json
import os
import stat
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import Homes, Identity, Shared
from thingprism.integrations.providers.common import links as links_module
from thingprism.integrations.providers.common.files import write_atomic
from thingprism.integrations.providers.common.links import Links
from thingprism.runner.instances.profiles import NotOurs, Profiles, window_key

HISTORY = Shared(name="sessions", group="history")
SETTINGS = Shared(name="config.toml", group="settings", kind="file")
LOG = Shared(name="history.jsonl", group="history", kind="file", copy_fallback=False)


@pytest.fixture
def homes(tmp_path: Path) -> Homes:
    original = tmp_path / "原来的 $home"
    original.mkdir()
    account = tmp_path / "a" / "12345678"
    account.mkdir(parents=True)
    return Homes(account=account, original=original)


def own(homes: Homes) -> Path:
    assert homes.account is not None
    return homes.account


# ------------------------------------------------------------------ links


def test_accounts_see_the_same_history_and_settings(homes: Homes) -> None:
    (homes.original / "config.toml").write_text("model = 1")
    assert Links(homes).apply([HISTORY, SETTINGS]) == []
    (own(homes) / "sessions" / "a.jsonl").write_text("x")
    assert (homes.original / "sessions" / "a.jsonl").read_text() == "x"
    assert (own(homes) / "config.toml").read_text() == "model = 1"
    # Again: nothing changes, nothing is reported.
    assert Links(homes).apply([HISTORY, SETTINGS]) == []


def test_a_link_replaced_when_saving_comes_back_and_keeps_what_was_saved(homes: Homes) -> None:
    (homes.original / "config.toml").write_text("model = 1")
    Links(homes).apply([SETTINGS])
    (own(homes) / "config.toml").unlink()
    (own(homes) / "config.toml").write_text("model = 2")
    notes = Links(homes).apply([SETTINGS])
    assert [n.what for n in notes] == ["saved_back"]
    assert (own(homes) / "config.toml").is_symlink()
    assert (homes.original / "config.toml").read_text() == "model = 2"
    before = list((own(homes) / ".tp" / "before").iterdir())
    assert [p.read_text() for p in before] == ["model = 1"]


def test_when_both_changed_the_original_wins_and_nothing_is_lost(homes: Homes) -> None:
    (homes.original / "config.toml").write_text("model = 1")
    Links(homes).apply([SETTINGS])
    (own(homes) / "config.toml").unlink()
    (own(homes) / "config.toml").write_text("mine")
    (homes.original / "config.toml").write_text("theirs")
    assert [n.what for n in Links(homes).apply([SETTINGS])] == ["set_aside"]
    assert (homes.original / "config.toml").read_text() == "theirs"
    assert (own(homes) / ".tp" / "aside" / "config.toml").read_text() == "mine"


def test_history_from_before_sharing_is_added_to_the_original(homes: Homes) -> None:
    (own(homes) / "sessions" / "2026").mkdir(parents=True)
    (own(homes) / "sessions" / "2026" / "mine.jsonl").write_text("mine")
    (own(homes) / "sessions" / "same.jsonl").write_text("mine")
    (homes.original / "sessions").mkdir()
    (homes.original / "sessions" / "same.jsonl").write_text("theirs")
    Links(homes).apply([HISTORY])
    assert (homes.original / "sessions" / "2026" / "mine.jsonl").read_text() == "mine"
    assert (homes.original / "sessions" / "same.jsonl").read_text() == "theirs"
    assert (own(homes) / ".tp" / "aside" / "sessions" / "same.jsonl").read_text() == "mine"


def test_not_sharing_any_more_removes_the_link_only(homes: Homes) -> None:
    Links(homes).apply([HISTORY])
    (homes.original / "sessions" / "a.jsonl").write_text("x")
    apart = Homes(account=homes.account, original=homes.original, share=frozenset({"settings"}))
    Links(apart).apply([HISTORY])
    assert not (own(homes) / "sessions").exists()
    assert (homes.original / "sessions" / "a.jsonl").exists()


def test_a_link_to_somewhere_else_is_corrected(homes: Homes, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (own(homes) / "sessions").symlink_to(elsewhere)
    Links(homes).apply([HISTORY])
    assert os.path.samefile(own(homes) / "sessions", homes.original / "sessions")
    assert elsewhere.is_dir()


def test_where_files_cannot_be_linked_a_copy_is_reconciled(
    homes: Homes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows without developer mode: folders are junctions, files are copies."""
    real = os.symlink

    def symlink(target: Path, link: Path, target_is_directory: bool = False) -> None:
        if not target_is_directory:
            raise OSError("a required privilege is not held by the client")
        real(target, link, target_is_directory=True)

    monkeypatch.setattr(links_module.os, "symlink", symlink)
    config, copy = homes.original / "config.toml", own(homes) / "config.toml"
    config.write_text("model = 1")
    assert [n.what for n in Links(homes).apply([SETTINGS, LOG])] == ["copied", "not_shared"]
    assert not copy.is_symlink() and copy.read_text() == "model = 1"
    config.write_text("model = 2")  # the user changes the original
    Links(homes).apply([SETTINGS])
    assert copy.read_text() == "model = 2"
    copy.write_text("model = 3")  # the tool changes its copy
    Links(homes).apply([SETTINGS])
    assert config.read_text() == copy.read_text() == "model = 3"


def test_writing_follows_a_link_and_keeps_the_mode(homes: Homes) -> None:
    config = homes.original / "config.toml"
    config.write_text("a")
    config.chmod(0o640)
    Links(homes).apply([SETTINGS])
    write_atomic(own(homes) / "config.toml", b"b")
    assert (own(homes) / "config.toml").is_symlink()
    assert config.read_text() == "b" and stat.S_IMODE(config.stat().st_mode) == 0o640
    assert [p.name for p in homes.original.iterdir()] == ["config.toml"]


# ------------------------------------------------------------------ profiles


def test_directories_are_short_private_and_marked(tmp_path: Path) -> None:
    profiles = Profiles(tmp_path / "tp")
    path = profiles.get("account", "0192-aaaa", "codex")
    assert path == profiles.get("account", "0192-aaaa", "codex") == profiles.find("account", "0192-aaaa")
    assert len(path.name) == 8 and path.parent.name == "a"
    assert stat.S_IMODE(path.stat().st_mode) == stat.S_IMODE(profiles.root.stat().st_mode) == 0o700
    assert json.loads((path / ".tp" / "owner.json").read_text())["provider"] == "codex"
    assert list(profiles.all("account")) == ["0192-aaaa"]


def test_a_name_that_is_taken_is_not_shared(tmp_path: Path) -> None:
    profiles = Profiles(tmp_path / "tp")
    short = profiles.get("account", "one", "codex")
    moved = short.with_name("moved")
    short.rename(moved)
    short.mkdir()  # someone else's directory with that very name
    (short / "theirs").write_text("x")
    mine = profiles.get("account", "one", "codex")
    assert mine != short and len(mine.name) == 12
    assert profiles.remove("account", "one")
    assert (short / "theirs").exists() and not mine.exists()


def test_removing_an_account_never_reaches_into_the_original(tmp_path: Path) -> None:
    profiles = Profiles(tmp_path / "tp")
    original = tmp_path / "original"
    account = profiles.get("account", "one", "codex")
    Links(Homes(account=account, original=original)).apply([HISTORY, SETTINGS])
    (original / "sessions" / "keep.jsonl").write_text("x")
    (account / "deep").mkdir()
    (account / "deep" / "link").symlink_to(original)
    assert profiles.remove("account", "one")
    assert not account.exists()
    assert (original / "sessions" / "keep.jsonl").read_text() == "x"
    assert not profiles.remove("account", "one")


def test_only_our_own_directories_are_removed(tmp_path: Path) -> None:
    profiles = Profiles(tmp_path / "tp")
    account = profiles.get("account", "one", "codex")
    away = tmp_path / "away"
    account.rename(away)
    account.symlink_to(away)
    with pytest.raises(NotOurs):
        profiles.remove("account", "one")
    assert (away / ".tp" / "owner.json").exists()


def test_who_signed_in_is_remembered_without_a_token(tmp_path: Path) -> None:
    profiles = Profiles(tmp_path / "tp")
    account = profiles.get("account", "one", "codex")
    assert profiles.known_identity(account) is None
    profiles.remember_identity(account, Identity(email="a@example.com", plan="Pro", key="abc"))
    known = profiles.known_identity(account)
    assert known is not None and (known.key, known.email) == ("abc", "a@example.com")


def test_copying_a_space_leaves_every_sign_in_behind(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    for name in (
        "User/settings.json",
        "User/snippets/a.json",
        "User/snippets/auth.json",
        "Cookies",
        "auth.json",
        "Cache/x",
    ):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_text(name)
    target.mkdir()
    copied = Profiles.copy_space(
        source, target, ["User/settings.json", "User/snippets", "auth.json"], ["auth.json"]
    )
    assert copied == ["User/settings.json", "User/snippets"]
    found = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
    assert found == ["User/settings.json", "User/snippets/a.json"]


def test_every_window_and_account_has_its_own_data() -> None:
    assert window_key("w", "a") != window_key("w", "b") != window_key("v", "b")
