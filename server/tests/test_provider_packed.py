"""Conversations that Codex has compressed (integrations/providers/common/packed.py): counted once like the
others, taken along as they were, and never a way to fill the memory."""

import io
import json
import logging
import time
import tracemalloc
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pytest
import zstandard

from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.codex.moving import CodexMoving
from thingprism.integrations.providers.codex.usage import CodexUsage
from thingprism.integrations.providers.common import jsonl, packed
from thingprism.runner import carrying

from .test_provider_usage import MODEL, meta, rollout, tokens, touch

ID = str(uuid.uuid4())


def compress(path: Path, *, keep: bool = False, sized: bool = True) -> Path:
    """As Codex does it: the time stays, and the plain file goes last."""
    goal, info, content = path.with_name(path.name + ".zst"), path.stat(), path.read_bytes()
    goal.write_bytes(zstandard.ZstdCompressor(write_content_size=sized).compress(content))
    touch(goal, info.st_mtime)
    if not keep:
        path.unlink()
    return goal


def talk(home: Path, number: str = ID, answers: int = 2) -> Path:
    said = [tokens((10, 0, n, 0), (10 * n, 0, n, 0)) for n in range(1, answers + 1)]
    return rollout(home, number, meta(number), MODEL, *said)


def read(home: Path, cursor: dict[str, Any], limit: int = 100) -> tuple[list[str], dict[str, Any], bool]:
    """The cursor travels as JSON."""
    batch = CodexUsage().read(home, json.loads(json.dumps(cursor)), limit)
    return [r.external_id for r in batch.records], batch.cursor, batch.more


# ------------------------------------------------------------------ counting


@pytest.mark.parametrize("sized", [True, False])
def test_what_was_counted_before_is_not_counted_again(
    tmp_path: Path, sized: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = talk(tmp_path)
    seen, cursor, _ = read(tmp_path, {})
    assert len(seen) == 2
    gone = compress(path, sized=sized)
    again, cursor, more = read(tmp_path, cursor)
    assert (again, more) == ([], False)
    monkeypatch.setattr(packed, "opened", lambda *_: pytest.fail("it is not unpacked for every look"))
    assert read(tmp_path, cursor)[0] == []
    monkeypatch.undo()
    # Somebody goes on with it: Codex unpacks it first, and only what is new counts.
    path.write_bytes(b"".join(packed.chunks(gone)))
    gone.unlink()
    with path.open("a") as out:
        out.write(json.dumps(tokens((10, 0, 9, 0), (30, 0, 12, 0))) + "\n")
    assert len(read(tmp_path, cursor)[0]) == 1


def test_one_that_was_compressed_from_the_start_counts(tmp_path: Path) -> None:
    plain, other, away = tmp_path / "plain", tmp_path / "packed", str(uuid.uuid4())
    for home in (plain, other):
        for path in (talk(home), talk(home / "archived_sessions", away)):
            if home == other:
                compress(path)
    expected = sorted(read(plain, {})[0])
    assert sorted(read(other, {})[0]) == expected and len(expected) == 4
    record = next(r for r in CodexUsage().read(other, {}, 100).records if r.conversation_id == ID)
    assert (record.model, record.project) == ("gpt-5.5-codex", "/code/shop")


def test_while_both_are_there_the_plain_one_counts(tmp_path: Path) -> None:
    path = talk(tmp_path)
    compress(path, keep=True).write_bytes(b"still being written")
    seen, cursor, _ = read(tmp_path, {})
    assert len(seen) == 2 and list(cursor["files"]) == [path.relative_to(tmp_path).as_posix()]


def test_in_parts_nothing_is_lost(tmp_path: Path) -> None:
    compress(talk(tmp_path, answers=11))
    talk(tmp_path, str(uuid.uuid4()), answers=5)
    seen: list[str] = []
    cursor: dict[str, Any] = {}
    for _ in range(20):
        found, cursor, more = read(tmp_path, cursor, 3)
        seen += found
        if not more:
            break
    assert len(seen) == len(set(seen)) == 16


def test_old_ones_stay_out_like_the_others(tmp_path: Path) -> None:
    touch(compress(talk(tmp_path)), time.time() - 90 * 86400)
    assert read(tmp_path, {})[0] == []


@pytest.mark.parametrize("damage", ["cut", "noise", "empty"])
def test_a_damaged_one_is_said_once_and_holds_up_nobody(
    tmp_path: Path, damage: str, caplog: pytest.LogCaptureFixture
) -> None:
    broken, other = compress(talk(tmp_path, answers=400)), talk(tmp_path, str(uuid.uuid4()))
    whole = broken.read_bytes()
    broken.write_bytes(
        {"cut": whole[: len(whole) // 2], "noise": b"nothing of the kind", "empty": b""}[damage]
    )
    with caplog.at_level(logging.WARNING, logger="thingprism.runner"):
        seen, cursor, more = read(tmp_path, {}, 1000)
        assert read(tmp_path, cursor)[0] == [] and not more
    assert len([i for i in seen if not i.startswith(ID)]) == 2, other
    assert len([r for r in caplog.records if broken.name in r.getMessage()]) == (damage == "noise")


def bomb(path: Path, line: bytes, times: int) -> Path:
    """Very small, and enormous inside."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as out, zstandard.ZstdCompressor(level=19).stream_writer(out) as writer:
        for _ in range(times):
            writer.write(line)
    return path


@pytest.mark.parametrize("line", [b"\0" * (1 << 20), b"x" * 1023 + b"\n"], ids=["one line", "many lines"])
def test_a_small_file_cannot_fill_the_memory(
    tmp_path: Path, line: bytes, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    most, opened = 24 << 20, packed.opened
    monkeypatch.setattr(packed, "opened", lambda path: opened(path, most))
    monkeypatch.setattr(jsonl, "LONGEST_LINE", 4 << 20)
    file = bomb(rollout(tmp_path, ID).with_suffix(".jsonl.zst"), line, (most * 2) // len(line))
    rollout(tmp_path, ID).unlink()
    assert file.stat().st_size < 64 * 1024
    tracemalloc.start()
    seen, cursor, more = read(tmp_path, {})
    used = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert (seen, more) == ([], False) and used < most
    assert "is left out" in caplog.text
    caplog.clear()
    assert read(tmp_path, cursor)[0] == [] and caplog.text == ""


# ------------------------------------------------------------------ taking along


def test_it_is_taken_along_as_it_was(tmp_path: Path) -> None:
    here, there = tmp_path / "here", tmp_path / "there"
    path = talk(here)
    content = path.read_bytes()
    gone = compress(path)
    found = CodexMoving().find(here, ID)
    assert found == {"2026/12/27/" + path.name: gone}
    files = carrying._unpacked(carrying._packed(found))
    CodexMoving().place(there, ID, files, tmp_path)
    (arrived,) = (there / "sessions").rglob("*.jsonl*")
    assert arrived.name == path.name and arrived.read_bytes() == content
    CodexMoving().put_away(here, ID)
    assert CodexMoving().find(here, ID) == {} and (gone.parent / f"{gone.name}.moved").is_file()


def test_of_two_the_plain_one_goes_and_both_are_put_away(tmp_path: Path) -> None:
    path = talk(tmp_path)
    compress(path, keep=True)
    assert list(CodexMoving().find(tmp_path, ID).values()) == [path]
    CodexMoving().put_away(tmp_path, ID)
    assert CodexMoving().find(tmp_path, ID) == {}
    assert sorted(p.suffix for p in path.parent.iterdir()) == [".moved", ".moved"]


def test_what_cannot_be_read_or_is_too_large_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = compress(talk(tmp_path, answers=400))

    def refused() -> str:
        with pytest.raises(ToolFailed) as caught:
            carrying._packed(CodexMoving().find(tmp_path, ID))
        return caught.value.reason.code

    monkeypatch.setattr(carrying, "LARGEST", 5000)
    assert refused() == "conversation_too_large"
    monkeypatch.undo()
    gone.write_bytes(b"nothing of the kind")
    assert refused() == "conversation_damaged" and gone.is_file()


def test_a_link_is_not_followed(tmp_path: Path) -> None:
    secret = tmp_path / "secret.zst"
    secret.write_bytes(zstandard.compress(b"x"))
    link = tmp_path / "sessions/2026/12/27" / f"rollout-1-{ID}.jsonl.zst"
    link.parent.mkdir(parents=True)
    link.symlink_to(secret)
    assert CodexMoving().find(tmp_path, ID) == {}


def test_plain_files_are_packed_as_before(tmp_path: Path) -> None:
    path = talk(tmp_path)
    with zipfile.ZipFile(io.BytesIO(carrying._packed({"a": path}))) as archive:
        assert archive.read("a") == path.read_bytes()
