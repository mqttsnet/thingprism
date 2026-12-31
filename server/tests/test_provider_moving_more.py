"""Cross-computer conversation carry (Carried) and sign-in move (Movable) for Grok Build and Kimi Code."""

import hashlib
import os
from pathlib import Path
from urllib.parse import quote

import pytest

from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.grok import PROVIDER as GROK
from thingprism.integrations.providers.grok.moving import GrokMoving
from thingprism.integrations.providers.kimi_code import PROVIDER as KIMI
from thingprism.integrations.providers.kimi_code.moving import KimiMoving


def test_grok_carry_round_trip_and_put_away(tmp_path: Path) -> None:
    src, dst = tmp_path / "src", tmp_path / "dst"
    old_cwd = quote("/old/project", safe="")
    conv = src / "sessions" / old_cwd / "grok-sess-1"
    conv.mkdir(parents=True)
    (conv / "usage.json").write_text('{"sessionId":"grok-sess-1","turns":[]}')
    (conv / "summary.json").write_text('{"title":"hello"}')

    mover = GrokMoving()
    found = mover.find(src, "grok-sess-1")
    assert set(found) == {"usage.json", "summary.json"}
    payload = {name: path.read_bytes() for name, path in found.items()}

    work = tmp_path / "new-work"
    work.mkdir()
    mover.place(dst, "grok-sess-1", payload, work)
    placed = dst / "sessions" / quote(os.path.realpath(work), safe="") / "grok-sess-1"
    assert (placed / "usage.json").read_text() == '{"sessionId":"grok-sess-1","turns":[]}'
    assert (placed / "summary.json").read_text() == '{"title":"hello"}'

    mover.put_away(src, "grok-sess-1")
    assert mover.find(src, "grok-sess-1") == {}
    assert GROK.movable is not None and GROK.movable.files == ("auth.json",)


def test_kimi_carry_round_trip_and_rejects_traversal(tmp_path: Path) -> None:
    src, dst = tmp_path / "src", tmp_path / "dst"
    conv = src / "sessions" / "ws-old" / "kimi-sess-1"
    (conv / "agents" / "main").mkdir(parents=True)
    (conv / "state.json").write_text('{"title":"fix"}')
    (conv / "agents" / "main" / "wire.jsonl").write_text('{"type":"usage.record"}\n')

    mover = KimiMoving()
    found = mover.find(src, "kimi-sess-1")
    assert set(found) == {"state.json", "agents/main/wire.jsonl"}
    payload = {name: path.read_bytes() for name, path in found.items()}

    work = tmp_path / "dest-work"
    work.mkdir()
    mover.place(dst, "kimi-sess-1", payload, work)
    expected_hash = hashlib.md5(os.path.realpath(work).encode(), usedforsecurity=False).hexdigest()
    placed = dst / "sessions" / expected_hash / "kimi-sess-1"
    assert (placed / "agents" / "main" / "wire.jsonl").read_text() == '{"type":"usage.record"}\n'

    with pytest.raises(ToolFailed):
        mover.place(dst, "kimi-sess-1", {"../escape.json": b"x"}, work)

    mover.put_away(src, "kimi-sess-1")
    assert mover.find(src, "kimi-sess-1") == {}
    assert KIMI.carried is not None
