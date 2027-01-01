"""Using a reset of a Codex plan: the one place that asks for it. Codex knows the request since 0.145."""

import contextlib
from collections.abc import Callable
from datetime import datetime

from ..base import Identity, QuotaReading, ResetOutcome, ResetUnsure, ToolCall, ToolFailed
from ..reasons import reason
from .app_server import AppServer, RpcError
from .errors import explain
from .isolation import read_identity
from .quota import read_quota

USE = "account/rateLimitResetCredit/consume"
SECONDS = 25.0
"""Codex itself gives up after ten."""
REFUSED = -32600
"""The request was not accepted, so nothing was sent to OpenAI. Any other error comes from sending it."""
OUTCOMES = {
    "reset": ResetOutcome.DONE,
    "alreadyRedeemed": ResetOutcome.BEFORE,
    "nothingToReset": ResetOutcome.NOTHING,
    "noCredit": ResetOutcome.NONE_LEFT,
}


def use_reset(
    call: ToolCall, attempt: str, check: Callable[[Identity | None], None], now: datetime
) -> tuple[ResetOutcome, QuotaReading | None]:
    with AppServer(call) as server:
        check(read_identity(server, call.homes.used))
        try:
            # Which one is left to OpenAI: a second try must not name another one than the first.
            answer = server.request(USE, {"idempotencyKey": attempt}, timeout=SECONDS)
        except RpcError as exc:
            if exc.unknown_method:
                raise ToolFailed(reason("reset_tool_too_old", tool="Codex")) from exc
            if exc.code == REFUSED:
                raise ToolFailed(explain(exc)) from exc
            raise ResetUnsure(reason("reset_unsure")) from exc
        except ToolFailed as exc:
            raise ResetUnsure(reason("reset_unsure")) from exc
        outcome = OUTCOMES.get(str(answer.get("outcome")))
        if outcome is None:
            raise ResetUnsure(reason("reset_unsure"))
        reading = None
        with contextlib.suppress(RpcError, ToolFailed):
            reading = read_quota(server, now)
        return outcome, reading
