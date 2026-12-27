"""Antigravity: one sign-in per computer, nothing kept apart, and never behind a proxy it does not keep to."""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.antigravity.quota import parse
from thingprism.integrations.providers.base import ToolFailed
from thingprism.integrations.providers.registry import registry
from thingprism.runner.protocol import AccountSpec, ProxySpec

from .computer import Computer

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)
PROVIDER = registry.get("antigravity")
QUOTA = {
    "plan_tier": "Google AI Pro",
    "quota": {
        "gemini-5h": {
            "remaining_fraction": 0.62,
            "reset_time": "2026-12-28T15:00:00Z",
            "reset_in_seconds": 9,
        },
        "gemini-weekly": {"remaining_fraction": 0.4, "reset_time": "2026-12-31T00:00:00+08:00"},
        "3p-5h": {"remaining_fraction": 0, "reset_time": "soon"},
    },
}


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    made.tools.install("agy")
    yield made
    made.close()


def account(computer: Computer, **more: Any) -> AccountSpec:
    return computer.account("antigravity", existing=True, **more)


def test_it_starts_in_a_terminal_with_the_sign_in_of_the_computer(computer: Computer) -> None:
    computer.environ |= {
        "GEMINI_API_KEY": "another account",
        "GOOGLE_GEMINI_BASE_URL": "https://elsewhere.test",
    }
    computer.supervisor.start(computer.spec(account(computer), resume="c-1"))
    call = computer.tools.wait_for_call("agy", mode="interactive")
    assert call["argv"] == ["--conversation", "c-1"]
    assert not {"GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL"} & set(call["names"])
    assert not (computer.home / ".gemini").exists(), "nothing is made or changed in its own directory"
    assert computer.profiles.all("account") == {}, "and no account has a directory of its own"


def test_an_account_with_a_proxy_is_not_started(computer: Computer) -> None:
    """It would send requests past the proxy and show the address of this computer."""
    proxy = ProxySpec(kind="http", host="127.0.0.1", port=9)
    spec = computer.spec(account(computer), proxy=proxy)
    with pytest.raises(ToolFailed) as refused:
        computer.supervisor.start(spec)
    assert refused.value.reason.code == "tool_ignores_proxy" and computer.tools.calls == []
    assert PROVIDER is not None and "proxy" not in PROVIDER.supports, "and the page knows it before"


def test_whether_somebody_is_signed_in_and_not_who(computer: Computer) -> None:
    assert PROVIDER is not None and PROVIDER.isolation is not None and not PROVIDER.tells_identity
    found = PROVIDER.isolation.identity(computer.call(account(computer)))
    assert found is not None and found.email is None and found.key is None
    computer.tools.set(agy_signed_in=False)
    assert PROVIDER.isolation.identity(computer.call(account(computer))) is None


def test_quota(computer: Computer) -> None:
    assert PROVIDER is not None and PROVIDER.quota is not None
    computer.tools.set(agy_usage=QUOTA)
    reading = PROVIDER.quota.read(computer.call(account(computer)), NOW)
    assert reading.error is None and reading.plan == "Google AI Pro"
    assert [(w.kind, w.scope, w.remaining) for w in reading.windows] == [
        ("five_hour", "Gemini", 62), ("week", "Gemini", 40), ("five_hour", "Claude · GPT", 0),
    ]  # fmt: skip
    assert reading.windows[1].resets_at == datetime(2026, 12, 30, 16, tzinfo=UTC)
    assert reading.windows[2].resets_at is None, "a time that cannot be read is unknown"
    computer.tools.set(agy_signed_in=False)
    error = PROVIDER.quota.read(computer.call(account(computer)), NOW).error
    assert error is not None and error.code == "sign_in_needed"


@pytest.mark.parametrize(
    "answer",
    [
        None, [], "text", {}, {"quota": {}}, {"quota": {"gemini-5h": {"remaining": 60}}},
        {"quota": {"gemini-5h": {"remaining_fraction": 60}}},
        {"quota": {"gemini-5h": {"remaining_fraction": None}}},
        {"quota": {"gemini-daily": {"remaining_fraction": 0.5}}},
    ],
)  # fmt: skip
def test_an_answer_of_another_shape_is_unknown_and_not_zero(answer: Any) -> None:
    reading = parse(answer, NOW)
    assert reading.windows == [] and reading.error is not None and reading.error.code == "quota_not_reported"


def test_it_is_for_one_person_and_never_in_the_gateway() -> None:
    assert PROVIDER is not None
    shown = PROVIDER.describe()
    assert shown.personal_only and "models" not in shown.supports and "resume" not in shown.supports
    assert PROVIDER.movable is None and PROVIDER.gateway is None
