"""GLM behind the gateway."""

import pytest

from thingprism.integrations.providers.zhipu.gateway import GATEWAY

from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_thinking_is_a_switch() -> None:
    sent = ask(GATEWAY, "responses")
    assert sent.url == "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    assert sent.body["thinking"] == {"type": "enabled"}
    off = ask(GATEWAY, "responses", reasoning={"effort": "none"})
    assert off.body["thinking"] == {"type": "disabled"}


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (429, "1302", "rate_limited"),
        (429, "1309", "quota_exhausted"),
        (429, "1311", "forbidden"),
        (429, "1317", "quota_exhausted"),
        (429, "1305", "upstream_error"),
        (429, "1113", "quota_exhausted"),
        (429, "1308", "quota_exhausted"),
        (401, "1003", "unauthorized"),
        (400, "1261", "too_long"),
        (400, "1301", "content_refused"),
        (400, "1214", "bad_request"),
        (500, "1999", "upstream_error"),
    ],
)
def test_its_numbers(status: int, code: str, kind: str) -> None:
    assert GATEWAY.failure(status, {}, {"error": {"code": code, "message": "……"}}).kind == kind
