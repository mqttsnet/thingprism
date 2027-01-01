"""The terminal inside ThingPrism: a real pseudo terminal, a process of its own, and who may look."""

import asyncio
import os
import stat
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from thingprism.integrations.providers.base import ToolFailed
from thingprism.runner.instances import process as processes
from thingprism.runner.screens import attach, known, last_words, wire
from thingprism.runner.screens.keys import Modes
from thingprism.runner.screens.known import ScreenId
from thingprism.runner.screens.questions import Questions
from thingprism.runner.screens.wire import Size

from .computer import Computer, wait_until

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="not offered on Windows")

TOOL = """
import os, sys, termios, tty, signal
tty.setcbreak(0)
def size(*_):
    now = os.get_terminal_size(0)  # not from COLUMNS, which test runners set
    print(f"size {now.columns}x{now.lines}", flush=True)
signal.signal(signal.SIGWINCH, size)
print("你好 tty", os.isatty(0) and os.isatty(1), flush=True)
while True:
    data = os.read(0, 1000)
    if data == b"q": print("bye", flush=True); sys.exit(3)
    if data == b"B": sys.stdout.write("x" * 3_000_000 + "\\nLAST\\n"); sys.stdout.flush(); continue
    print("got", data.decode(), flush=True)
"""


class Place:
    def __init__(self, root: Path) -> None:
        self.run = root / "run"
        self.run.mkdir()
        self.work = root / '我的 $HOME & "x"'
        self.work.mkdir()
        self.run_id = uuid.uuid4()
        self.screen: ScreenId | None = None

    def start(self, program: str = TOOL) -> ScreenId:
        command = [sys.executable, "-u", "-c", program]
        self.screen = known.start(command, self.work, self.run, self.run_id)
        return self.screen


@pytest.fixture
def place(tmp_path: Path) -> Iterator[Place]:
    made = Place(tmp_path)
    yield made
    known.stop(made.run, made.run_id)


async def see(
    connection: known.Connection, wanted: Callable[[bytes], bool], seen: bytearray | None = None
) -> bytes:
    """Everything shown until ``wanted``; a new start empties it, as it does in a terminal."""
    shown = seen if seen is not None else bytearray()
    async with asyncio.timeout(20):
        async for kind, content in connection.frames():
            if kind == wire.CLEAR:
                shown.clear()
            elif kind == wire.OUTPUT:
                shown += content
            elif kind == wire.ENDED:
                shown += b"<ended>"
            if wanted(bytes(shown)):
                return bytes(shown)
    raise AssertionError(bytes(shown)[-300:])


def test_it_is_a_real_terminal_with_typing_and_size(place: Place) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen) as viewer:
            shown = await see(viewer, lambda s: b"True" in s)
            assert "你好 tty True".encode() in shown
            await viewer.type("中文 $(id)".encode())
            assert "got 中文 $(id)".encode() in await see(viewer, lambda s: b"got" in s and s.endswith(b"\n"))
            await viewer.resize(Size(cols=101, rows=33))
            await see(viewer, lambda s: b"size 101x33" in s)

    asyncio.run(use())


def test_who_comes_later_sees_what_was_there(place: Place) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen) as first:
            await see(first, lambda s: b"True" in s)
            await first.type(b"one")
            await see(first, lambda s: b"got one" in s)
        async with known.connect(screen) as second, known.connect(screen) as third:
            for viewer in (second, third):
                shown = await see(viewer, lambda s: b"got one" in s)
                assert "你好".encode() in shown
            await third.type(b"two")
            for viewer in (second, third):
                await see(viewer, lambda s: b"got two" in s)

    asyncio.run(use())


def test_nobody_looks_without_the_token(place: Place) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen.model_copy(update={"token": "guess"})) as stranger:
            async with asyncio.timeout(10):
                assert [frame async for frame in stranger.frames()] == []
        reader, writer = await asyncio.open_connection("127.0.0.1", screen.port)
        writer.write(b"GET / HTTP/1.1\r\n\r\n")
        async with asyncio.timeout(10):
            assert await reader.read() == b""
        writer.close()

    asyncio.run(use())
    file = known._file(place.run, place.run_id)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert [p.name for p in place.run.iterdir()] == [file.name], "the configuration with the token is gone"


def test_much_output_stops_nobody_and_only_the_end_is_kept(place: Place) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen) as viewer:
            await see(viewer, lambda s: b"True" in s)
            await viewer.type(b"B")
            await see(viewer, lambda s: b"LAST" in s)
        async with known.connect(screen) as later:
            shown = await see(later, lambda s: b"LAST" in s)
            assert len(shown) < 700_000 and "你好".encode() not in shown

    asyncio.run(use())


def test_the_end_is_seen_and_the_process_goes(place: Place, monkeypatch: pytest.MonkeyPatch) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen) as viewer:
            await see(viewer, lambda s: b"True" in s)
            await viewer.type(b"q")
            assert (await see(viewer, lambda s: b"<ended>" in s)).endswith(b"bye\r\n<ended>")
        async with known.connect(screen) as late:
            assert b"bye" in await see(late, lambda s: b"<ended>" in s), "how it went can still be read"

    asyncio.run(use())
    assert known.find(place.run, place.run_id) == screen
    known.stop(place.run, place.run_id)
    assert known.find(place.run, place.run_id) is None
    assert processes.state(screen.process) is processes.Known.GONE


def test_keys_and_pasted_text_are_what_the_program_asked_for() -> None:
    modes = Modes()
    assert (modes.key("up"), modes.key("enter"), modes.key("ctrl_c")) == (b"\x1b[A", b"\r", b"\x03")
    assert modes.pasted("a\r\nb\tc") == b"a\rb\tc"
    modes.saw(b"text\x1b[?1;2004h more")
    assert modes.key("up") == b"\x1bOA"
    assert modes.pasted("a\nb") == b"\x1b[200~a\nb\x1b[201~", "in one piece: the line break sends nothing"
    # Nothing in a text can act as a key, or end the pasted piece early.
    assert modes.pasted("x\x1b[201~\r\x03rm\x9b2J\x00") == b"\x1b[200~x[201~\nrm2J\x1b[201~"
    for piece in (b"\x1b", b"[?20", b"04l"):  # cut by the size of what was read
        modes.saw(piece)
    assert not modes.pasting and modes.application_arrows


def test_the_screen_translates_keys_and_text(place: Place) -> None:
    screen = place.start()

    async def use() -> None:
        async with known.connect(screen) as viewer:
            await see(viewer, lambda s: b"True" in s)
            await viewer.paste("第一行\x1b\n")
            await see(viewer, lambda s: "got 第一行".encode() in s)
            await viewer.press("up")
            await see(viewer, lambda s: b"got \x1b[A" in s)

    asyncio.run(use())


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_a_window_of_a_tool_in_our_own_terminal(tmp_path: Path, tool: str) -> None:
    computer = Computer(tmp_path)
    try:
        account = computer.account(tool)
        computer.sign_in(account, "a@example.com")
        record = computer.supervisor.start(computer.spec(account, terminal="thingprism"))
        assert record.screen and record.verified
        call = computer.tools.wait_for_call(tool, mode="interactive")
        assert call["pid"] == record.process.pid and call["cwd"] == str(computer.project)
        screen = known.find(computer.profiles.run, record.run_id)
        assert screen is not None and processes.state(screen.process) is processes.Known.RUNNING
        # Found again after a restart, and gone with the window.
        again = computer.new_supervisor()
        assert [r.screen for r in again.records.all()] == [True]
        assert again.stop(record.instance_id).state == "ended"
        assert known.find(computer.profiles.run, record.run_id) is None
        assert processes.state(screen.process) is processes.Known.GONE
        assert [p.name for p in computer.profiles.run.iterdir() if "screen" in p.name] == []
    finally:
        computer.close()


def test_the_users_own_terminal_can_attach_and_leave(tmp_path: Path) -> None:
    """``thingprism attach`` in a terminal of its own, as the user has it."""
    computer = Computer(tmp_path)
    outer = tmp_path / "outer"
    outer.mkdir()
    number = uuid.uuid4()
    try:
        account = computer.account("claude")
        computer.sign_in(account, "a@example.com")
        record = computer.supervisor.start(computer.spec(account, terminal="thingprism"))
        name = record.spec.name
        command = [
            sys.executable,
            "-m",
            "thingprism.cli",
            "attach",
            name,
            "--folder",
            str(computer.profiles.root),
        ]
        around = known.start(command, tmp_path, outer, number)

        async def use() -> None:
            async with known.connect(around) as terminal:
                await see(terminal, lambda s: b"fake claude is here" in s)
                await terminal.type("你好".encode())
                await see(terminal, lambda s: "你好".encode() in s)
                await terminal.type(b"\x1d")
                await see(terminal, lambda s: b"<ended>" in s)

        asyncio.run(use())
        assert processes.state(record.process) is processes.Known.RUNNING, "leaving ends nothing"
        assert isinstance(attach.find([computer.profiles.run], str(record.instance_id)[-8:]), tuple)
        there = attach.find([tmp_path / "none", computer.profiles.run], "gibt es nicht")
        assert isinstance(there, list) and [r.instance_id for r in there] == [record.instance_id]
    finally:
        known.stop(outer, number)
        computer.close()


def test_a_tool_that_ends_at_once_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer = Computer(tmp_path)
    try:
        account = computer.account("claude")
        computer.sign_in(account, "a@example.com")
        computer.tools.set(refuse="a@example.com")
        with pytest.raises(ToolFailed) as caught:
            computer.supervisor.start(computer.spec(account, terminal="thingprism"))
        assert caught.value.reason.code == "tool_ended_early"
        assert [p.name for p in computer.profiles.run.iterdir() if "screen" in p.name] == []
        # Nobody was looking yet, so what it said is kept for a while, and until it is opened again.
        words = computer.supervisor.last_words
        (instance_id,) = words._kept
        said = words.of(instance_id)
        assert said is not None and "Error: something went wrong" in said and "\x1b" not in said
        monkeypatch.setattr(last_words, "KEPT_SECONDS", -1.0)
        assert words.of(instance_id) is None
    finally:
        computer.close()


ASKING = r"""
import os, sys, termios, tty
tty.setraw(0)
os.write(1, b"\x1b[6n")
where = os.read(0, 100)  # waits for the answer, as some tools do before they start
os.write(1, b"\x1b]11;?\x07\x1b[")
os.write(1, b"c")
what = os.read(0, 100)
os.write(1, b"answers " + repr((where, what)).encode() + b" end")
os.read(0, 100)
"""


def test_the_terminal_answers_a_program_while_nobody_looks(place: Place) -> None:
    screen = place.start(ASKING)

    async def use() -> None:
        for _ in range(2):  # and who looks, now or later, gets no question that their terminal would answer
            async with known.connect(screen) as viewer:
                shown = await see(viewer, lambda s: s.endswith(b" end"))
                assert shown == b"answers " + repr((b"\x1b[1;1R", b"\x1b[?1;2c")).encode() + b" end"

    asyncio.run(use())


@pytest.mark.parametrize(
    ("written", "shown", "answers"),
    [
        ([b"a\x1b[6nb"], b"ab", b"\x1b[1;1R"),
        ([b"a\x1b", b"[", b"6", b"n"], b"a", b"\x1b[1;1R"),
        ([b"\x1b[31mred\x1b[", b"0m"], b"\x1b[31mred\x1b[0m", b""),
        ([b"\x1b[?u\x1b[c"], b"", b"\x1b[?1;2c"),
        ([b"\x1b[?2026$p\x1b[?2026h"], b"\x1b[?2026h", b"\x1b[?2026;0$y"),
        ([b"\x1b]10;?\x1b\\\x1b]0;title\x07"], b"\x1b]0;title\x07", b""),
        ([b"\x1b[5n\x1b[>c"], b"", b"\x1b[0n\x1b[>0;0;0c"),
        (["中".encode()[:1], "中".encode()[1:]], "中".encode(), b""),
        ([b"end\x1b"], b"end\x1b", b""),
    ],
)
def test_questions_are_taken_out_and_nothing_else(written: list[bytes], shown: bytes, answers: bytes) -> None:
    questions = Questions()
    taken = [questions.take(part) for part in written]
    assert b"".join(s for s, _ in taken) + questions.rest() == shown
    assert b"".join(a for _, a in taken) == answers


def test_closing_the_screen_ends_the_program(place: Place) -> None:
    script = place.work / "tool.py"
    script.write_text("import os, time\nopen('pid', 'w').write(str(os.getpid()))\ntime.sleep(600)\n")
    known.start([sys.executable, str(script)], place.work, place.run, place.run_id)
    wait_until(lambda: (place.work / "pid").exists() and (place.work / "pid").read_text())
    pid = int((place.work / "pid").read_text())
    known.stop(place.run, place.run_id)

    def gone() -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return processes.identify(pid) is None

    wait_until(gone)
    time.sleep(0)
