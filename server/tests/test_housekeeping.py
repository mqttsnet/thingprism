"""What gets old goes, and one job's trouble does not stop the others."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from thingprism import housekeeping
from thingprism.core.db import utcnow
from thingprism.modules.pools.models import ConversationBinding
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.models import UsageRecord
from thingprism.modules.usage.schemas import UsageReport

from .hub import KEY_PROVIDER, TOOL, Hub


def test_old_conversations_and_old_usage_go(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    now = utcnow()
    account = hub.account("公司", provider=KEY_PROVIDER)
    pool = {"name": "API", "use": "gateway", "account_ids": [str(account)]}
    pool_id = hub.call("POST", "/pools", status=201, json=pool)["id"]
    ages = {"a": 1, "b": 8, "c": 399, "d": 401}
    with hub.session() as session:
        for digest, days in ages.items():
            row = ConversationBinding(digest=digest, account_id=account, workspace_id=hub.ws)
            row.pool_id, row.used_at = uuid.UUID(pool_id), now - timedelta(days=days)
            session.add(row)
        reports = [
            UsageReport(
                source="tool", provider=TOOL, external_id=name, at=now - timedelta(days=days), tokens=None
            )
            for name, days in ages.items()
        ]
        usage.record(session, hub.ws, reports)

    def broken(_session: Any, _now: Any) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(housekeeping, "JOBS", ((timedelta(hours=1), broken), *housekeeping.JOBS))
    housekeeping.Housekeeper(hub.app.state.session_factory).tick(now)

    with hub.session() as session:
        assert session.scalars(select(ConversationBinding.digest)).all() == ["a"]
        assert sorted(session.scalars(select(UsageRecord.external_id))) == ["a", "b", "c"]


def test_each_job_has_its_own_pace(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[str] = []

    def often(_session: Any, _now: Any) -> None:
        done.append("often")

    def seldom(_session: Any, _now: Any) -> None:
        done.append("seldom")

    monkeypatch.setattr(housekeeping, "JOBS", ((timedelta(minutes=1), often), (timedelta(hours=1), seldom)))
    keeper, now = housekeeping.Housekeeper(hub.app.state.session_factory), utcnow()
    for minute in (0, 0.5, 1, 2, 61):
        keeper.tick(now + timedelta(minutes=minute))
    assert (done.count("often"), done.count("seldom")) == (4, 2)
