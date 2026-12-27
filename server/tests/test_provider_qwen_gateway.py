"""Qwen behind the gateway."""

import pytest

from thingprism.integrations.providers.qwen.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_thinking_is_a_switch() -> None:
    assert ask(GATEWAY, "responses").body["enable_thinking"] is True
    sent = ask(GATEWAY, "responses", reasoning={"effort": "none"})
    assert sent.body["enable_thinking"] is False and "reasoning_effort" not in sent.body


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (429, "Throttling.RateQuota", "rate_limited"),
        (429, "limit_requests", "rate_limited"),
        (429, "insufficient_quota", "rate_limited"),  # tokens per minute, in spite of its name
        (429, "Throttling.AllocationQuota", "rate_limited"),
        (429, "Throttling.Concurrency", "too_many_parallel"),
        (429, "Throttling.ServiceOverloaded", "upstream_error"),
        (429, "BudgetLimitExceeded", "quota_exhausted"),
        (403, "AccountOverdue", "quota_exhausted"),
        (504, "timeout.data_inspection", "upstream_error"),
        (400, "Arrearage", "quota_exhausted"),
        (403, "AllocationQuota.FreeTierOnly", "quota_exhausted"),
        (400, "DataInspectionFailed", "content_refused"),
        (401, "InvalidApiKey", "unauthorized"),
    ],
)
def test_its_errors(status: int, code: str, kind: str) -> None:
    assert GATEWAY.failure(status, {}, {"error": {"code": code, "message": "x"}}).kind == kind


def test_an_address_of_its_own_serves_both_protocols() -> None:
    """The documentation gives every workspace one, with a path for each protocol."""
    place = "https://ws1.ap-southeast-1.maas.aliyuncs.com"
    for given in (f"{place}/compatible-mode/v1", f"{place}/apps/anthropic/"):
        assert ask(GATEWAY, "chat", base_url=given).url == f"{place}/compatible-mode/v1/chat/completions"
        assert ask(GATEWAY, "messages", base_url=given).url == f"{place}/apps/anthropic/v1/messages"
        assert GATEWAY.models_url(given) == f"{place}/compatible-mode/v1/models"
    relay = ask(GATEWAY, "chat", base_url="https://relay.example/qwen/v1")
    assert relay.url == "https://relay.example/qwen/v1/chat/completions"


def test_only_models_that_talk_are_listed() -> None:
    names = ["qwen3-max", "qwen-mt-plus", "wan2.5-t2v", "text-embedding-v4", "qwen3-asr-flash"]
    assert [m.id for m in GATEWAY.read_models([{"id": name} for name in names])] == ["qwen3-max"]
