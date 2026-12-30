"""Cross-replica gateway in-flight concurrency counting and remote request cancellation."""

import asyncio
import uuid
from datetime import timedelta

from thingprism.core.db import utcnow
from thingprism.core.schemas import Reason
from thingprism.modules.gateway.callers import Caller
from thingprism.modules.gateway.models import GatewayInFlight
from thingprism.modules.gateway.running import Requests

from .hub import Hub


def _caller(workspace_id: uuid.UUID, app_id: uuid.UUID, user_id: uuid.UUID | None = None) -> Caller:
    return Caller(
        app_id=app_id,
        workspace_id=workspace_id,
        name="Multi-Replica App",
        icon="",
        pool_id=None,
        models=None,
        mcp=False,
        user_id=user_id,
    )


def test_cross_replica_busy_accounts_and_remote_stop(hub: Hub) -> None:
    factory = hub.app.state.session_factory
    replica_a = Requests(replica_id="replica-a")
    replica_b = Requests(replica_id="replica-b")
    replica_a.configure(factory, shared=True)
    replica_b.configure(factory, shared=True)

    app_id = uuid.uuid4()
    acc_1 = uuid.uuid4()
    acc_2 = uuid.uuid4()
    req_a = uuid.uuid4()
    req_b = uuid.uuid4()

    async def scenario() -> None:
        r_a = replica_a.begin(_caller(hub.ws, app_id), req_a)
        r_b = replica_b.begin(_caller(hub.ws, app_id), req_b)
        replica_a.set_account(r_a, acc_1)
        replica_b.set_account(r_b, acc_1)

        # Insert a stale row on a dead replica to verify it is ignored and pruned.
        with factory.begin() as session:
            session.add(
                GatewayInFlight(
                    request_id=uuid.uuid4(),
                    workspace_id=hub.ws,
                    app_id=app_id,
                    account_id=acc_2,
                    replica_id="dead-replica",
                    started_at=utcnow() - timedelta(minutes=45),
                )
            )

        # Both replicas see total concurrency = 2 for acc_1, and ignore stale acc_2.
        assert replica_a.busy_accounts(hub.ws) == {acc_1: 2}
        assert replica_b.busy_accounts(hub.ws) == {acc_1: 2}

        # Replica A pauses/revokes the app -> Replica B's in-flight request is cut via poll_remote_stops.
        why = Reason(code="gateway_app_paused", text="应用已暂停", params={})
        with factory.begin() as session:
            replica_a.stop_after_commit(session, lambda c: c.app_id == app_id, why, app_id=app_id)
        await asyncio.sleep(0)
        assert r_a.cut.done() and r_a.cut.result().code == "gateway_app_paused"
        assert not r_b.cut.done()

        assert replica_b.poll_remote_stops() == 1
        await asyncio.sleep(0)
        assert r_b.cut.done() and r_b.cut.result().code == "gateway_app_paused"

        replica_a.over(r_a)
        replica_b.over(r_b)
        assert replica_a.busy_accounts(hub.ws) == {}

    asyncio.run(scenario())
