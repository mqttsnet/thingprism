"""MiniMax behind the gateway."""

import pytest

from thingprism.integrations.llm.errors import UpstreamFailure
from thingprism.integrations.providers.minimax.gateway import GATEWAY

from .llm_fakes import Script
from .vendor_gateway import ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_reasoning_comes_apart_from_the_text() -> None:
    assert ask(GATEWAY, "responses").body["reasoning_split"] is True
    assert "reasoning_split" not in ask(GATEWAY, "chat").body


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        (1002, "rate_limited"),
        (1004, "unauthorized"),
        (1008, "quota_exhausted"),
        (1026, "content_refused"),
        (2013, "bad_request"),
        (2061, "forbidden"),
        (2062, "rate_limited"),
        (2067, "quota_exhausted"),
        (1000, "upstream_error"),
    ],
)
def test_errors_with_status_200(code: int, kind: str) -> None:
    body = {"base_resp": {"status_code": code, "status_msg": "no"}, "choices": None}
    with pytest.raises(UpstreamFailure) as caught:
        ask(GATEWAY, "responses", script=Script(body=body))
    assert caught.value.kind == kind


def test_the_same_numbers_in_its_other_protocol() -> None:
    error = {"type": "error", "error": {"type": "api_error", "message": "insufficient balance (1008)"}}
    assert GATEWAY.failure(500, {}, error).kind == "quota_exhausted"
