"""Automatic low-frequency recovery probing for long-resting gateway API keys."""

from datetime import timedelta

import httpx2

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Cooldown
from thingprism.modules.gateway.serving import Gateway
from thingprism.modules.gateway.worker import ModelLists

from .hub import KEY_PROVIDER, Hub


def _set_cooldown(hub: Hub, account_id, scope: str, *, remaining: timedelta, age: timedelta) -> None:
    now = utcnow()
    with hub.session() as session:
        accounts.cool_down(session, account_id, scope, now + remaining, reason("rate_limited"))
        row = session.get(Cooldown, (account_id, scope))
        assert row is not None
        row.updated_at = now - age


def test_whole_account_cooldown_recovers_early_via_zero_token_models_probe(hub: Hub) -> None:
    aid = hub.account("Recoverable Key", provider=KEY_PROVIDER)
    with hub.session() as session:
        row = accounts.get(session, hub.ws, aid)
        accounts.keep_key(hub.app.state.secret_box, row, "sk-recover-test")

    _set_cooldown(hub, aid, "", remaining=timedelta(hours=2), age=timedelta(minutes=10))

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": "gpt-4o-mini"}]})
        return httpx2.Response(404)

    gw = Gateway(
        hub.app.state.session_factory, hub.app.state.secret_box, transport=httpx2.MockTransport(respond)
    )
    worker = ModelLists(hub.app.state.session_factory, hub.app.state.secret_box, gw)

    recovered = worker.probe_cooling(hub.ws)
    assert recovered == 1

    with hub.session() as session:
        assert session.get(Cooldown, (aid, "")) is None


def test_failed_probe_preserves_deadline_and_backs_off(hub: Hub) -> None:
    aid = hub.account("Still Limited Key", provider=KEY_PROVIDER)
    with hub.session() as session:
        row = accounts.get(session, hub.ws, aid)
        accounts.keep_key(hub.app.state.secret_box, row, "sk-limited-test")

    _set_cooldown(hub, aid, "", remaining=timedelta(hours=2), age=timedelta(minutes=10))
    with hub.session() as session:
        row = session.get(Cooldown, (aid, ""))
        assert row is not None
        original_until = row.until
        original_updated = row.updated_at

    def respond(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(429, json={"error": {"message": "rate limited"}})

    gw = Gateway(
        hub.app.state.session_factory, hub.app.state.secret_box, transport=httpx2.MockTransport(respond)
    )
    worker = ModelLists(hub.app.state.session_factory, hub.app.state.secret_box, gw)

    assert worker.probe_cooling(hub.ws) == 0

    with hub.session() as session:
        row = session.get(Cooldown, (aid, ""))
        assert row is not None
        assert row.until == original_until
        assert row.updated_at > original_updated

    # Immediately running again must skip because updated_at was just touched (no probe storm).
    with hub.session() as session:
        assert accounts.probeable_api_cooldowns(session, hub.ws, utcnow()) == []


def test_per_model_cooldown_recovers_via_live_probe(hub: Hub) -> None:
    aid = hub.account("Model Key", provider=KEY_PROVIDER)
    with hub.session() as session:
        row = accounts.get(session, hub.ws, aid)
        accounts.keep_key(hub.app.state.secret_box, row, "sk-model-test")

    _set_cooldown(hub, aid, "gpt-4o-mini", remaining=timedelta(hours=1), age=timedelta(minutes=10))

    def respond(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={"id": "c1", "choices": [{"message": {"role": "assistant", "content": "ok"}}]},
        )

    gw = Gateway(
        hub.app.state.session_factory, hub.app.state.secret_box, transport=httpx2.MockTransport(respond)
    )
    worker = ModelLists(hub.app.state.session_factory, hub.app.state.secret_box, gw)

    assert worker.probe_cooling(hub.ws) == 1
    with hub.session() as session:
        assert session.get(Cooldown, (aid, "gpt-4o-mini")) is None


def test_short_remaining_cooldown_is_not_probed(hub: Hub) -> None:
    aid = hub.account("Short Rest Key", provider=KEY_PROVIDER)
    _set_cooldown(hub, aid, "", remaining=timedelta(minutes=2), age=timedelta(minutes=10))

    with hub.session() as session:
        assert accounts.probeable_api_cooldowns(session, hub.ws, utcnow()) == []
