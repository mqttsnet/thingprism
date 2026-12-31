import os
import platform
import subprocess
import sys

import pytest

from thingprism import cli
from thingprism.core import memory
from thingprism.core.child_env import child_env

COUNT = """
import ctypes, threading
from thingprism.core import memory
if {limited}:
    assert memory.few_arenas()
libc = ctypes.CDLL(None)
libc.malloc.restype = libc.fopen.restype = ctypes.c_void_p
together, done = threading.Barrier(12), threading.Event()
def work():
    libc.malloc(1000)
    together.wait()
    done.wait()
threads = [threading.Thread(target=work, daemon=True) for _ in range(11)]
[t.start() for t in threads]
together.wait()
out = ctypes.c_void_p(libc.fopen(b"/dev/stdout", b"w"))
libc.malloc_info(0, out)
libc.fclose(out)
"""


@pytest.mark.skipif(platform.libc_ver()[0] != "glibc", reason="only glibc has arenas")
def test_threads_share_two_arenas(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)

    def arenas(*, limited: bool) -> int:
        code = COUNT.format(limited=limited)
        done = subprocess.run(  # noqa: S603 - our own code
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        return done.stdout.count("<heap nr=")

    assert arenas(limited=False) > memory.ARENAS
    assert arenas(limited=True) <= memory.ARENAS


def test_it_is_left_alone_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MALLOC_ARENA_MAX", "4")
    assert not memory.few_arenas()
    monkeypatch.delenv("MALLOC_ARENA_MAX")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert not memory.few_arenas()


class Begun(Exception):
    pass


@pytest.mark.parametrize("command", ["all", "api"])
def test_the_server_begins_with_it(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    """Later there are threads, each with a pool of its own already. It holds for this process alone: nothing
    is set that a program we start would inherit."""
    done: list[str] = []

    def settings() -> None:
        raise Begun

    monkeypatch.delenv("MALLOC_ARENA_MAX", raising=False)
    monkeypatch.setattr(memory, "few_arenas", lambda: done.append("few"))
    monkeypatch.setattr(cli, "Settings", settings)
    with pytest.raises(Begun):
        cli.main([command])
    assert done == ["few"]
    assert "MALLOC_ARENA_MAX" not in child_env() and "MALLOC_ARENA_MAX" not in os.environ
