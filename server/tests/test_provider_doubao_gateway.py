"""Doubao behind the gateway."""

import pytest

from thingprism.integrations.providers.doubao.gateway import GATEWAY

from .vendor_gateway import CODEX, ask, says_done


def test_every_client_is_answered() -> None:
    says_done(GATEWAY)


def test_codex_is_passed_on_and_claude_code_translated() -> None:
    assert ask(GATEWAY, "responses").body == CODEX | {"model": "model-1"}
    assert ask(GATEWAY, "messages").body["thinking"] == {"type": "enabled"}


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (429, "RateLimitExceeded.EndpointTPMExceeded", "rate_limited"),
        (429, "ModelAccountRpmRateLimitExceeded", "rate_limited"),
        (429, "QuotaExceeded", "quota_exhausted"),
        (429, "ServerOverloaded", "upstream_error"),
        (403, "AccountOverdueError", "quota_exhausted"),
        (400, "SensitiveContentDetected", "content_refused"),
        (401, "AuthenticationError", "unauthorized"),
    ],
)
def test_its_errors(status: int, code: str, kind: str) -> None:
    assert GATEWAY.failure(status, {}, {"error": {"code": code, "message": "x"}}).kind == kind


def test_only_models_that_talk_are_listed() -> None:
    names = ["doubao-seed-2-0-pro", "doubao-seedream-5", "doubao-seedance-2", "doubao-embedding"]
    assert [m.id for m in GATEWAY.read_models([{"id": name} for name in names])] == ["doubao-seed-2-0-pro"]
