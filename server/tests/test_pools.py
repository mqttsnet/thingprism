"""Pools (modules/pools): making and changing them, the one question everybody asks (``pick``), moving
running windows, asking first, the history, and who may use what. The rules themselves are in
``test_pool_policy.py``."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow
from thingprism.modules.accounts import service as accounts
from thingprism.modules.pools import ports, service
from thingprism.modules.pools.policy import MIN_STAY
from thingprism.modules.pools.schemas import ActiveUse

from .conftest import add_member, login_as
from .hub import KEY_PROVIDER, OTHER_TOOL, TOOL, Hub


@dataclass
class FakeWindows:
    """The windows of the workspace. A switch happens at once and is recorded, as instances do it."""

    hub: Hub
    open: list[ActiveUse] = field(default_factory=list)
    switched: list[tuple[str, uuid.UUID, bool]] = field(default_factory=list)
    stopped: list[str] = field(default_factory=list)

    def start(
        self, name: str, pool_id: str, account_id: uuid.UUID, since: datetime | None = None
    ) -> ActiveUse:
        use = ActiveUse(
            uuid.uuid4(),
            name,
            uuid.UUID(pool_id),
            account_id,
            since or utcnow() - MIN_STAY - timedelta(minutes=1),
        )
        self.open.append(use)
        return use

    def active(self, session: Any, workspace_id: uuid.UUID) -> list[ActiveUse]:
        return list(self.open)

    def switch(
        self,
        session: Any,
        workspace_id: uuid.UUID,
        instance_id: uuid.UUID,
        account_id: uuid.UUID,
        reason: Reason,
        automatic: bool,
    ) -> None:
        at = next(i for i, u in enumerate(self.open) if u.instance_id == instance_id)
        before = self.open[at]
        assert before.pool_id is not None
        self.open[at] = replace(before, account_id=account_id, since=utcnow())
        self.switched.append((before.name, account_id, automatic))
        service.record_switch(
            session,
            workspace_id,
            pool_id=before.pool_id,
            instance_id=instance_id,
            from_account_id=before.account_id,
            to_account_id=account_id,
            reason=reason,
            automatic=automatic,
        )

    def stop(self, session: Any, workspace_id: uuid.UUID, instance_id: uuid.UUID, reason: Reason) -> None:
        self.stopped += [u.name for u in self.open if u.instance_id == instance_id]
        self.open = [u for u in self.open if u.instance_id != instance_id]


@pytest.fixture
def windows(hub: Hub) -> Iterator[FakeWindows]:
    before = ports.windows()
    fake = FakeWindows(hub)
    ports.connect_users(fake)
    yield fake
    ports.connect_users(before)


def make(hub: Hub, accounts_: list[uuid.UUID], **more: Any) -> dict[str, Any]:
    body = {"name": "主力池", "provider": TOOL, "account_ids": [str(a) for a in accounts_], **more}
    return hub.call("POST", "/pools", status=201, json=body)


def review(hub: Hub, now: datetime | None = None) -> None:
    with hub.session() as session:
        service.review(session, hub.ws, now or utcnow())


def pick(hub: Hub, pool: dict[str, Any], **more: Any) -> service.Choice:
    with hub.session() as session:
        return service.pick(session, hub.ws, uuid.UUID(pool["id"]), utcnow(), **more)


# ---------------------------------------------------------------- the page


def test_a_pool_shows_who_is_next_and_why_the_others_are_not(hub: Hub, windows: FakeWindows) -> None:
    good, low, out, unknown = (hub.account(n) for n in ("甲", "乙", "丙", "丁"))
    hub.quota(good, 81, 62)
    hub.quota(low, 12, 71)
    hub.call("PATCH", f"/accounts/{out}", json={"paused": True})
    pool = make(hub, [low, out, unknown, good])
    windows.start("商城后端", pool["id"], low)

    [shown] = hub.call("GET", "/pools")

    told = {m["account_id"]: (m["state"], m["reason"]["code"], m["remaining"]) for m in shown["members"]}
    assert told == {
        str(good): ("next", "most_left", 62),
        str(low): ("using", "low_five_hour", 12),
        str(out): ("skipped", "account_paused", None),
        str(unknown): ("idle", "quota_unknown", None),
    }
    assert (shown["next_account_id"], shown["next_reason"]["code"]) == (str(good), "most_left")
    assert shown["remaining"] == round((62 + 12) / 2), "unknown is left out, not counted as 0"
    assert next(m for m in shown["members"] if m["account_id"] == str(low))["used_by"] == ["商城后端"]
    listed = {a["id"]: a["pool_id"] for a in hub.call("GET", "/accounts")}
    assert set(listed.values()) == {pool["id"]}


def test_credits_beside_the_limits_do_not_make_an_account_unknown(hub: Hub) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    now = utcnow()

    def read(account: uuid.UUID, *windows: QuotaWindow) -> None:
        reading = QuotaReading(windows=list(windows), source="test", observed_at=now)
        hub.with_session(lambda s: accounts.record_quota(s, account, reading, now))

    credits = QuotaWindow(kind="credits", amount="12.50")
    read(first, QuotaWindow(kind="five_hour", remaining=78), QuotaWindow(kind="week", remaining=60), credits)
    read(second, credits)
    pool = make(hub, [first, second])
    left = {m["account_id"]: m["remaining"] for m in pool["members"]}
    assert left == {str(first): 60, str(second): None}, "with nothing but credits it stays unknown"
    assert (pool["next_account_id"], pool["next_reason"]["code"]) == (str(first), "most_left")
    assert pool["remaining"] == 60


def test_settings_change_one_by_one(hub: Hub) -> None:
    pool = make(hub, [])
    assert (pool["strategy"], pool["limit_five_hour"], pool["limit_week"]) == ("most", 15, 5)
    assert (pool["on_low"], pool["when_empty"], pool["sticky"]) == ("ask", "wait", True)
    changed = hub.call("PATCH", f"/pools/{pool['id']}", json={"strategy": "reset", "limit_week": 0})
    assert (changed["strategy"], changed["limit_week"], changed["name"]) == ("reset", 0, "主力池")
    assert hub.refused("PATCH", f"/pools/{pool['id']}", json={"limit_week": 101})["status"] == 422
    hub.call("DELETE", f"/pools/{pool['id']}", status=204)
    assert hub.refused("GET", f"/pools/{pool['id']}")["code"] == "pool_not_found"


def test_members_are_ordered_and_an_account_is_in_one_pool_only(hub: Hub) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    one = make(hub, [first, second], strategy="order")
    order = [
        {"account_id": str(second), "limit_five_hour": 40},
        {"account_id": str(first), "backup": True, "paused": True},
    ]
    out = hub.call("PUT", f"/pools/{one['id']}/members", json=order)
    shown = [(m["account_id"], m["backup"], m["paused"], m["limit_five_hour"]) for m in out["members"]]
    assert shown == [(str(second), False, False, 40), (str(first), True, True, None)]

    hub.call("POST", f"/pools/{one['id']}/pin", json={"account_id": str(first)})
    two = make(hub, [first], name="第二个")

    assert [m["account_id"] for m in two["members"]] == [str(first)]
    left = hub.call("GET", f"/pools/{one['id']}")
    assert [m["account_id"] for m in left["members"]] == [str(second)]
    assert left["pinned_account_id"] is None, "it was pinned there"
    twice = [{"account_id": str(second)}, {"account_id": str(second)}]
    assert hub.refused("PUT", f"/pools/{one['id']}/members", json=twice)["code"] == "pool_member_twice"


def test_what_does_not_belong_into_a_pool(hub: Hub) -> None:
    tool, other, key = (
        hub.account(),
        hub.account(provider=OTHER_TOOL),
        hub.account("公司", provider=KEY_PROVIDER),
    )
    body = {"name": "x", "provider": TOOL, "account_ids": [str(other)]}
    assert hub.refused("POST", "/pools", json=body)["code"] == "pool_other_provider"
    body = {"name": "x", "use": "gateway", "account_ids": [str(tool)]}
    assert hub.refused("POST", "/pools", json=body)["code"] == "pool_needs_api_key"
    assert hub.refused("POST", "/pools", json={"name": "x", "provider": KEY_PROVIDER})["status"] == 409
    assert hub.call("GET", "/pools") == [], "nothing half-made stays"
    gateway = hub.call(
        "POST", "/pools", status=201, json={"name": "API", "use": "gateway", "account_ids": [str(key)]}
    )
    assert gateway["provider"] is None
    same = [hub.account(n, identity_key="k1") for n in ("甲", "乙")]
    refused = hub.refused(
        "POST", "/pools", json={"name": "x", "provider": TOOL, "account_ids": [str(a) for a in same]}
    )
    assert (refused["code"], refused["params"]) == ("pool_same_account", {"name": "甲"})


# ---------------------------------------------------------------- the one question


def test_page_launch_and_gateway_get_the_same_answer(hub: Hub) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    hub.quota(first, 30, 40)
    hub.quota(second, 90, 90)
    pool = make(hub, [first, second])
    choice = pick(hub, pool)
    assert str(choice.account_id) == hub.call("GET", f"/pools/{pool['id']}")["next_account_id"] == str(second)
    assert pick(hub, pool, exclude={second}).account_id == first
    assert pick(hub, pool, only={first}).account_id == first
    assert pick(hub, pool, only=set()).account_id is None


def test_taking_turns_goes_round(hub: Hub) -> None:
    members = [hub.account(n) for n in ("甲", "乙", "丙")]
    for account in members:
        hub.quota(account, 80, 80)
    pool = make(hub, members, strategy="turn")
    round_one = [pick(hub, pool).account_id for _ in range(3)]
    assert sorted(map(str, round_one)) == sorted(map(str, members))
    assert [pick(hub, pool).account_id for _ in range(3)] == round_one


def test_a_conversation_stays_with_its_account_until_that_fails(hub: Hub) -> None:
    first, second = (hub.account(n, provider=KEY_PROVIDER) for n in ("甲", "乙"))
    pool = hub.call(
        "POST",
        "/pools",
        status=201,
        json={"name": "API", "use": "gateway", "strategy": "turn", "account_ids": [str(first), str(second)]},
    )
    begun = pick(hub, pool, conversation="talk-1").account_id
    assert begun is not None
    assert {pick(hub, pool, conversation="talk-1").account_id for _ in range(4)} == {begun}
    other = second if begun == first else first
    hub.with_session(lambda s: accounts.failed(s, begun, "big", "rate_limited", utcnow()))
    assert pick(hub, pool, conversation="talk-1", model="small").account_id == begun
    assert pick(hub, pool, conversation="talk-1", model="big").account_id == other
    assert pick(hub, pool, conversation="talk-1", model="small").account_id == other, "it has moved"
    with hub.session() as session:
        from thingprism.modules.pools.models import ConversationBinding

        [binding] = session.query(ConversationBinding).all()
        assert "talk" not in binding.digest, "only a digest is kept"


# ---------------------------------------------------------------- moving windows


def test_automatic_switching_moves_every_window_of_the_account_once(hub: Hub, windows: FakeWindows) -> None:
    low, good, better = (hub.account(n) for n in ("甲", "乙", "丙"))
    for account, left in ((low, 9), (good, 60), (better, 90)):
        hub.quota(account, left, 80)
    pool = make(hub, [low, good, better], on_low="auto")
    windows.start("一", pool["id"], low)
    windows.start("二", pool["id"], low)

    for _ in range(5):
        review(hub)

    assert windows.switched == [("一", better, True), ("二", better, True)]
    events = hub.call("GET", f"/pools/{pool['id']}/events")
    assert len(events) == 2, "one line for each switch that happened"
    assert {(e["from_name"], e["to_name"], e["reason"]["code"], e["automatic"]) for e in events} == {
        ("甲", "丙", "low_five_hour", True)
    }
    notes = hub.call("GET", "/notifications?category=account_switched")["items"]
    assert notes[0]["title_reason"]["params"] == {"pool": "主力池", "after": "丙"}


def test_a_window_is_not_moved_on_old_numbers_but_they_are_read_again(hub: Hub, windows: FakeWindows) -> None:
    computer = hub.computer()
    low, good = hub.account("甲", computer=computer), hub.account("乙")
    hub.quota(low, 9, 80, at=utcnow() - timedelta(hours=2), five_resets=timedelta(hours=9))
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good], on_low="auto")
    windows.start("一", pool["id"], low)
    review(hub)
    assert windows.switched == []
    from thingprism.modules.accounts.models import QuotaState

    with hub.session() as session:
        state = session.get_one(QuotaState, low)
        assert state.next_at is not None and state.next_at <= utcnow(), "to be read at the next round"


def test_asking_first_waits_for_a_yes(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("甲"), hub.account("乙")
    hub.quota(low, 9, 80)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good])
    use = windows.start("一", pool["id"], low)
    path = f"/pools/{pool['id']}"

    for _ in range(3):
        review(hub)

    assert windows.switched == []
    question = hub.call("GET", path)["suggestion"]
    assert (question["from_account_id"], question["to_account_id"]) == (str(low), str(good))
    assert (
        question["instance_ids"] == [str(use.instance_id)] and question["reason"]["code"] == "low_five_hour"
    )
    assert len(hub.call("GET", "/notifications?category=account_switched")["items"]) == 1, "asked once"

    answered = hub.call("POST", f"{path}/suggestion", json={"accept": True})

    assert answered["suggestion"] is None and windows.switched == [("一", good, False)]
    [event] = hub.call("GET", f"{path}/events")
    assert event["automatic"] is False
    assert hub.refused("POST", f"{path}/suggestion", json={"accept": True})["code"] == "pool_suggestion_gone"


def test_a_no_stands_until_the_account_cannot_go_on(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("甲"), hub.account("乙")
    hub.quota(low, 9, 80)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good])
    windows.start("一", pool["id"], low)
    review(hub)
    declined = hub.call("POST", f"/pools/{pool['id']}/suggestion", json={"accept": False})
    assert declined["suggestion"] is None
    review(hub)
    assert hub.call("GET", f"/pools/{pool['id']}")["suggestion"] is None
    hub.quota(low, 0, 80)
    review(hub)
    assert hub.call("GET", f"/pools/{pool['id']}")["suggestion"]["reason"]["code"] == "used_up"
    hub.quota(low, 80, 80)
    review(hub)
    assert hub.call("GET", f"/pools/{pool['id']}")["suggestion"] is None, "nothing to ask any more"


@pytest.mark.parametrize(("when_empty", "stopped"), [("wait", []), ("stop", ["一"])])
def test_when_everything_is_used_up(
    hub: Hub, windows: FakeWindows, when_empty: str, stopped: list[str]
) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    hub.quota(first, 0, 50, five_resets=timedelta(hours=2))
    hub.quota(second, 0, 50, five_resets=timedelta(hours=1))
    pool = make(hub, [first, second], on_low="auto", when_empty=when_empty)
    windows.start("一", pool["id"], first)
    for _ in range(3):
        review(hub)
    assert windows.stopped == stopped and windows.switched == []
    [note] = hub.call("GET", "/notifications?category=all_used_up")["items"]
    assert (
        note["title_reason"]["code"] == "note_pool_stuck" and note["detail_reason"]["code"] == "note_back_at"
    )
    shown = hub.call("GET", f"/pools/{pool['id']}")
    assert (shown["next_account_id"], shown["next_reason"]["code"]) == (None, "all_used_up")
    assert shown["earliest_return_account_id"] == str(second)


def test_only_telling_changes_nothing(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("甲"), hub.account("乙")
    pool = make(hub, [low, good], on_low="tell")
    hub.quota(low, 9, 80)
    hub.quota(good, 90, 90)
    windows.start("一", pool["id"], low)
    for _ in range(3):
        review(hub)
    assert windows.switched == [] and hub.call("GET", f"/pools/{pool['id']}")["suggestion"] is None
    notes = [n["title_reason"]["code"] for n in hub.call("GET", "/notifications?category=quota_low")["items"]]
    assert notes.count("note_account_low") == 1


def test_going_back_pins_the_account_so_that_it_stays(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("甲"), hub.account("乙")
    hub.quota(low, 9, 80)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good], on_low="auto")
    windows.start("一", pool["id"], low)
    review(hub)
    [event] = hub.call("GET", f"/pools/{pool['id']}/events")

    back = hub.call("POST", f"/pools/{pool['id']}/events/{event['id']}/revert")

    assert back["pinned_account_id"] == str(low)
    assert windows.switched[-1] == ("一", low, False)
    for _ in range(3):
        review(hub)
    assert len(windows.switched) == 2, "pinned: no rule moves it again"
    again = hub.refused("POST", f"/pools/{pool['id']}/events/{event['id']}/revert")
    assert again["code"] == "pool_event_not_revertible"


def test_an_account_that_was_left_comes_back_when_it_has_recovered(hub: Hub, windows: FakeWindows) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    hub.quota(first, 9, 80)
    hub.quota(second, 90, 90)
    pool = make(hub, [first, second], on_low="auto")
    windows.start("一", pool["id"], first)
    review(hub)
    hub.quota(second, 10, 80)
    later = utcnow() + MIN_STAY + timedelta(seconds=1)
    hub.quota(first, 20, 80)  # above the limit, but not clearly
    review(hub, later)
    assert len(windows.switched) == 1
    hub.quota(first, 95, 80)
    review(hub, later)
    assert [w[1] for w in windows.switched] == [second, first]


# ---------------------------------------------------------------- who may use it


def test_members_use_only_the_pools_granted_to_them(hub: Hub) -> None:
    from thingprism.core.errors import Forbidden
    from thingprism.modules.usage import service as usage
    from thingprism.modules.workspace import service as workspace

    first = make(hub, [hub.account("甲")])
    make(hub, [hub.account("乙")], name="别的")
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    people = {m["email"]: m["user_id"] for m in hub.call("GET", "/members")}
    user = people["member@example.com"]
    grant = [{"user_id": user, "monthly_tokens": 1000}]
    assert hub.call("PUT", f"/pools/{first['id']}/grants", json=grant) == [
        {**grant[0], "pool_id": first["id"]}
    ]
    stranger = [{"user_id": str(uuid.uuid4())}]
    assert hub.refused("PUT", f"/pools/{first['id']}/grants", json=stranger)["code"] == "pool_grant_stranger"

    def require(pool_id: str) -> str | None:
        with hub.session() as session:
            ctx = workspace.member_context(session, hub.ws, uuid.UUID(user))
            assert ctx is not None
            try:
                service.require_use(session, ctx, uuid.UUID(pool_id))
            except Forbidden as exc:
                return exc.code
        return None

    assert require(first["id"]) is None
    with hub.session() as session:
        from thingprism.core.schemas import TokenCount
        from thingprism.modules.usage.schemas import UsageReport

        spent = UsageReport(
            source="gateway",
            provider=TOOL,
            external_id="r1",
            user_id=uuid.UUID(user),
            at=utcnow(),
            tokens=TokenCount.of(input=900, output=100),
        )
        usage.record(session, hub.ws, [spent])
    assert require(first["id"]) == "pool_limit_reached"

    login_as(hub.client, "member@example.com")
    assert [p["name"] for p in hub.call("GET", "/pools")] == ["主力池"]
    assert hub.refused("PATCH", f"/pools/{first['id']}", json={"name": "x"})["code"] == "permission_denied"


def test_switching_by_hand_is_written_down_too(hub: Hub, windows: FakeWindows) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    pool = make(hub, [first, second])
    use = windows.start("一", pool["id"], first)
    with hub.session() as session:
        windows.switch(session, hub.ws, use.instance_id, second, reason("switched_by_hand"), False)
    [event] = hub.call("GET", f"/pools/{pool['id']}/events")
    assert (event["reason"]["code"], event["automatic"], event["reverted"]) == (
        "switched_by_hand",
        False,
        False,
    )
    assert hub.call("GET", "/notifications?category=account_switched")["items"] == []
