"""The AI runtime's hook bus (core/hooks.py), and the "acting through" context it hands to hooks
(core/invocation.py)."""

import logging
import threading
import uuid

import pytest

from thingprism.core.hooks import ALLOW, Decision, HookBus, HookEvent, Verdict
from thingprism.core.invocation import Via, ViaKind, acting_via, current_via

PRE = HookEvent.PRE_TOOL_USE


def test_handlers_run_in_order_and_can_be_removed() -> None:
    bus = HookBus()
    calls: list[str] = []
    bus.on(HookEvent.POST_TOOL_USE, lambda _: calls.append("b"), order=20)
    remove = bus.on(HookEvent.POST_TOOL_USE, lambda _: calls.append("a"), order=10)
    bus.on(HookEvent.POST_TOOL_USE, lambda _: calls.append("c"), order=20)
    bus.emit(HookEvent.POST_TOOL_USE, None)
    assert calls == ["a", "b", "c"]

    remove()
    remove()  # twice is harmless
    calls.clear()
    bus.emit(HookEvent.POST_TOOL_USE, None)
    assert calls == ["b", "c"]


def test_the_strictest_verdict_wins() -> None:
    bus = HookBus()
    assert bus.gate(PRE, None) == ALLOW

    bus.on(PRE, lambda _: None)
    bus.on(PRE, lambda _: Verdict(Decision.ALLOW, "可以"))
    assert bus.gate(PRE, None).decision is Decision.ALLOW

    bus.on(PRE, lambda _: Verdict(Decision.ASK, "发布前问一下"))
    bus.on(PRE, lambda _: Verdict(Decision.ASK, "第二个原因"))
    assert bus.gate(PRE, None) == Verdict(Decision.ASK, "发布前问一下")

    bus.on(PRE, lambda _: Verdict(Decision.DENY, "这个账号只允许人工发布"))
    bus.on(PRE, lambda _: Verdict(Decision.ALLOW))
    assert bus.gate(PRE, None) == Verdict(Decision.DENY, "这个账号只允许人工发布")


def test_a_failing_gate_asks_and_a_failing_observer_is_skipped(caplog: pytest.LogCaptureFixture) -> None:
    bus = HookBus()

    def broken(_: object) -> Verdict | None:
        raise RuntimeError("boom")

    bus.on(PRE, broken, name="broken-rule")
    verdict = bus.gate(PRE, None)
    assert verdict.decision is Decision.ASK and verdict.reason

    seen: list[str] = []
    bus.on(HookEvent.POST_TOOL_USE, broken, order=1)
    bus.on(HookEvent.POST_TOOL_USE, lambda _: seen.append("after"), order=2)
    with caplog.at_level(logging.ERROR, logger="thingprism.core.hooks"):
        bus.emit(HookEvent.POST_TOOL_USE, None)
    assert seen == ["after"]
    assert "broken-rule" in caplog.text


def test_slow_handlers_are_logged(caplog: pytest.LogCaptureFixture) -> None:
    now = [0.0]
    bus = HookBus(clock=lambda: now[0])

    def slow(_: object) -> None:
        now[0] += 0.35

    def quick(_: object) -> None:
        now[0] += 0.05

    bus.on(HookEvent.POST_TOOL_USE, slow, name="slow-hook")
    bus.on(HookEvent.POST_TOOL_USE, quick, name="quick-hook")
    with caplog.at_level(logging.WARNING, logger="thingprism.core.hooks"):
        bus.emit(HookEvent.POST_TOOL_USE, None)
    assert "slow-hook" in caplog.text and "350 ms" in caplog.text
    assert "quick-hook" not in caplog.text


def test_acting_via_marks_the_block_and_restores_on_errors() -> None:
    task = uuid.uuid4()
    assert current_via() is None
    outer = Via(ViaKind.AGENT, task, "AI 助手 · 周复盘")
    with acting_via(outer):
        assert current_via() == outer and outer.value == f"agent:{task}"
        inner = Via(ViaKind.MCP, None, "MCP · 客户端")
        with pytest.raises(ValueError), acting_via(inner):
            assert current_via() is inner and inner.value == "mcp:"
            raise ValueError
        assert current_via() == outer

        # Another thread starts without it: each request or run sets its own.
        other: list[Via | None] = []
        thread = threading.Thread(target=lambda: other.append(current_via()))
        thread.start()
        thread.join()
        assert other == [None]
    assert current_via() is None
