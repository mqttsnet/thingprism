"""What the gateway sends without anybody asking: lists of models, and nothing that takes a token. An account
that rests is not tried by the server, neither with a question to a model nor by taking a list of models for
a sign that it answers again."""

import uuid
from datetime import timedelta

import httpx2
import pytest

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Cooldown
from thingprism.modules.gateway.serving import Gateway
from thingprism.modules.gateway.worker import ModelLists

from .hub import KEY_PROVIDER, Hub


@pytest.mark.parametrize(
    ("scope", "why"), [("gpt-4o-mini", "rate_limited"), ("", "quota_exhausted"), ("", "forbidden")]
)
def test_an_account_that_rests_is_left_alone_until_its_time_is_over(hub: Hub, scope: str, why: str) -> None:
    account_id = hub.account("Key", provider=KEY_PROVIDER)
    until = utcnow() + timedelta(hours=2)
    with hub.session() as session:
        accounts.keep_key(hub.app.state.secret_box, accounts.get(session, hub.ws, account_id), "sk-rests")
        accounts.cool_down(session, account_id, scope, until, reason(why))
        _began(session, account_id, scope)
    asked: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        asked.append(f"{request.method} {request.url.path}")
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": "gpt-4o-mini"}]})
        return httpx2.Response(200, json={"id": "c1", "choices": [{"message": {"content": "ok"}}]})

    state = hub.app.state
    gateway = Gateway(state.session_factory, state.secret_box, transport=httpx2.MockTransport(respond))
    lists = ModelLists(state.session_factory, state.secret_box, gateway)
    for _ in range(3):
        lists.round()

    assert {line.partition(" ")[0] for line in asked} == {"GET"}, "only reading, never a question to a model"
    with hub.session() as session:
        row = session.get(Cooldown, (account_id, scope))
        assert row is not None and row.until == until


def _began(session, account_id: uuid.UUID, scope: str) -> None:
    row = session.get(Cooldown, (account_id, scope))
    assert row is not None
    row.updated_at = utcnow() - timedelta(minutes=30)
