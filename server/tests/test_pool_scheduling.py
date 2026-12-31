"""Weighted scheduling, per-member concurrency limits, and automatic sticky-session spillover."""

import uuid
from datetime import UTC, datetime, timedelta

from thingprism.core.db import utcnow
from thingprism.modules.pools import policy, service
from thingprism.modules.pools.policy import Member, Rules, Window

from .hub import KEY_PROVIDER, Hub

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


def _member(
    account_id: uuid.UUID,
    *,
    position: int = 0,
    weight: int = 1,
    max_concurrency: int | None = None,
    pick_count: int = 0,
    in_use: int = 0,
    remaining: int | None = 80,
    backup: bool = False,
) -> Member:
    windows = (Window("five_hour", remaining),) if remaining is not None else ()
    return Member(
        account_id=account_id,
        position=position,
        backup=backup,
        weight=weight,
        max_concurrency=max_concurrency,
        pick_count=pick_count,
        in_use=in_use,
        windows=windows,
        fresh=remaining is not None,
    )


def test_weighted_strategy_distributes_proportionally_for_metered_and_quota_members() -> None:
    heavy = uuid.uuid4()
    light = uuid.uuid4()
    rules = Rules(strategy="weighted", sticky=False)

    # Metered / API-key style (no quota percentages): smooth 3:1 distribution across 8 picks.
    counts = {heavy: 0, light: 0}
    for _ in range(8):
        members = [
            _member(heavy, position=0, weight=3, pick_count=counts[heavy], remaining=None),
            _member(light, position=1, weight=1, pick_count=counts[light], remaining=None),
        ]
        choice = policy.choose(rules, members, NOW)
        assert choice.account_id is not None
        assert choice.reason.code == "quota_unknown_used"
        counts[choice.account_id] += 1
    assert counts == {heavy: 6, light: 2}

    # Subscription / quota-based members: smooth 3:1 ratio and weighted_share reason.
    counts = {heavy: 0, light: 0}
    for _ in range(8):
        members = [
            _member(heavy, position=0, weight=3, pick_count=counts[heavy], remaining=80),
            _member(light, position=1, weight=1, pick_count=counts[light], remaining=80),
        ]
        choice = policy.choose(rules, members, NOW)
        assert choice.account_id is not None
        assert choice.reason.code == "weighted_share"
        counts[choice.account_id] += 1
    assert counts == {heavy: 6, light: 2}


def test_concurrency_cap_triggers_sticky_spillover_without_kicking_running_window() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    rules = Rules(strategy="most", sticky=True)

    # Account A is sticky-bound and at max_concurrency=1; incoming request spills over smoothly to B.
    members = [
        _member(a, position=0, max_concurrency=1, in_use=1, remaining=90),
        _member(b, position=1, max_concurrency=2, in_use=0, remaining=70),
    ]
    choice = policy.choose(rules, members, NOW, bound=a)
    assert choice.account_id == b
    why = policy.why_not(members[0], NOW)
    assert why is not None
    assert why.code == "concurrency_full"

    # When every member is at max_concurrency, choose reports none_available cleanly.
    all_busy = [
        _member(a, position=0, max_concurrency=1, in_use=1, remaining=90),
        _member(b, position=1, max_concurrency=1, in_use=1, remaining=70),
    ]
    none_left = policy.choose(rules, all_busy, NOW, bound=a)
    assert none_left.account_id is None
    assert none_left.reason.code == "none_available"

    # Existing running window holding A's slot must NOT be evicted because of max_concurrency.
    switch = policy.should_switch(rules, members, a, NOW - timedelta(minutes=10), NOW)
    assert switch is None


def test_pool_api_persists_weights_concurrency_and_gateway_spillover(hub: Hub) -> None:
    aid = hub.account("Big Key", provider=KEY_PROVIDER)
    bid = hub.account("Small Key", provider=KEY_PROVIDER)
    a, b = str(aid), str(bid)
    pool = hub.call(
        "POST",
        "/pools",
        status=201,
        json={"name": "Gateway Weighted", "use": "gateway", "provider": None, "account_ids": [a, b]},
    )

    updated = hub.call("PATCH", f"/pools/{pool['id']}", json={"strategy": "weighted", "sticky": True})
    assert updated["strategy"] == "weighted"

    members_res = hub.call(
        "PUT",
        f"/pools/{pool['id']}/members",
        json=[
            {"account_id": a, "backup": False, "paused": False, "weight": 3, "max_concurrency": 1},
            {"account_id": b, "backup": False, "paused": False, "weight": 1, "max_concurrency": 2},
        ],
    )
    by_id = {m["account_id"]: m for m in members_res["members"]}
    assert by_id[a]["weight"] == 3
    assert by_id[a]["max_concurrency"] == 1
    assert by_id[b]["weight"] == 1
    assert by_id[b]["max_concurrency"] == 2

    pid = uuid.UUID(pool["id"])

    # Sequential gateway picks follow 3:1 ratio when unpinned and conversation varies.
    picks: list[uuid.UUID] = []
    with hub.session() as session:
        for i in range(4):
            chosen = service.pick(session, hub.ws, pid, utcnow(), conversation=f"conv-{i}")
            assert chosen.account_id is not None
            picks.append(chosen.account_id)
    assert picks.count(aid) == 3
    assert picks.count(bid) == 1

    # Sticky conversation spills over when the bound account hits max_concurrency.
    with hub.session() as session:
        first = service.pick(session, hub.ws, pid, utcnow(), conversation="sticky-conv")
        assert first.account_id is not None
        first_id = first.account_id
        spill = service.pick(session, hub.ws, pid, utcnow(), conversation="sticky-conv", busy={first_id: 2})
        assert spill.account_id is not None
        assert spill.account_id != first_id
