"""What waits for a person: every source, who sees it, and that it goes away by itself."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.identity.models import User
from thingprism.modules.instances.models import Instance
from thingprism.modules.pools.models import PoolSuggestion
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.transfer.models import SignInMove, SignInMoveItem

from .conftest import add_member, login_as, login_owner
from .hub import TOOL, Computer, Hub


def window(hub: Hub, computer: Computer, name: str = "商城后端", **values: Any) -> uuid.UUID:
    with hub.session() as session:
        row = Instance(
            workspace_id=hub.ws,
            device_id=computer.id,
            name=name,
            provider=TOOL,
            working_dir="/work",
            open_mode="cli",
            space="new",
            **{"state": "waiting", "state_since": utcnow()} | values,
        )
        session.add(row)
        session.flush()
        return row.id


def proxy(hub: Hub, name: str, **values: Any) -> uuid.UUID:
    with hub.session() as session:
        row = Proxy(workspace_id=hub.ws, name=name, kind="http", host="proxy.example", port=8080, **values)
        session.add(row)
        session.flush()
        return row.id


def titles(hub: Hub) -> list[str]:
    return [item["title"]["text"] for item in hub.call("GET", "/todo")]


def test_nothing_waits(hub: Hub) -> None:
    computer = hub.computer()
    hub.account("工作", computer=computer)
    window(hub, computer, state="running")
    assert hub.call("GET", "/todo") == []


def test_a_window_waits_for_approval(hub: Hub) -> None:
    here, there = hub.computer(), hub.computer("公司 Mac", embedded=False)
    account = hub.account("工作", computer=here)
    old = window(hub, here, active_account_id=account, state_since=utcnow() - timedelta(minutes=3))
    window(hub, there, "手机端")

    first, second = hub.call("GET", "/todo")

    assert first["id"] == f"waiting:{old}" and first["kind"] == "waiting"
    assert first["title"] == {
        "code": "todo_waiting",
        "text": "「商城后端」等你批准",
        "params": {"name": "商城后端"},
    }
    assert first["detail"] is None and first["action"] == "approve" and first["provider"] == TOOL
    assert first["refs"]["instance_id"] == str(old) and first["refs"]["account_id"] == str(account)
    assert first["since"] < second["since"]  # who has waited longest comes first
    # On another computer nothing can be brought to the front.
    assert second["detail"]["text"] == "在「公司 Mac」上" and second["action"] == "look"

    with hub.session() as session:
        session.get_one(Instance, old).state = "running"
    there.set(last_seen_at=utcnow() - timedelta(minutes=10))  # nobody knows what its window does
    assert hub.call("GET", "/todo") == []


def test_a_window_elsewhere_is_approved_from_here_when_its_screen_can_be_seen(hub: Hub) -> None:
    there = hub.computer("公司 Mac", embedded=False)
    window(hub, there, "桌面版")
    window(hub, there, "命令行", screen=True, state_since=utcnow() + timedelta(minutes=1))
    assert [item["action"] for item in hub.call("GET", "/todo")] == ["look", "approve"]


def test_other_peoples_computers_are_not_told_about(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    members = hub.call("GET", "/members")
    member = next(m["user_id"] for m in members if m["email"] == "member@example.com")
    window(hub, hub.computer("她的电脑", owner_id=uuid.UUID(member)), "私事")

    assert titles(hub) == []
    login_as(hub.client, "member@example.com")
    assert titles(hub) == ["「私事」等你批准"]


def test_a_proxy_that_nobody_uses_is_no_task(hub: Hub) -> None:
    down = proxy(hub, "东京", state="down", error_code="proxy_unreachable")
    moved = proxy(
        hub,
        "旧金山",
        state="changed",
        exit_ip="2.2.2.2",
        exit_country="US",
        pending_exit={"ip": "1.1.1.1", "country": "NL"},
    )
    assert hub.call("GET", "/todo") == []

    hub.account("甲", proxy_id=down)
    hub.account("乙", proxy_id=down)
    hub.account("丙", proxy_id=moved)
    first, second = hub.call("GET", "/todo")

    assert first["title"]["text"] == "代理「东京」连不上了" and first["detail"]["params"] == {"count": 2}
    assert second["title"]["text"] == "代理「旧金山」的出口换了国家"
    assert second["detail"]["params"] == {"before": "US", "after": "NL", "count": 1}
    assert {first["refs"]["proxy_id"], second["refs"]["proxy_id"]} == {str(down), str(moved)}
    assert first["action"] == second["action"] == "change_proxy"


def test_accounts_to_sign_in_again_and_about_to_end(hub: Hub) -> None:
    today = utcnow().date()
    lost = hub.account("个人")
    with hub.session() as session:
        accounts.set_status(session, session.get_one(Account, lost), accounts.AccountStatus.NEEDS_LOGIN)
    for name, days in (("后天", 2), ("明天", 1), ("今天", 0), ("过了", -4), ("还早", 4)):
        hub.account(name, expires_on=today + timedelta(days=days))
    hub.account("停用", expires_on=today, paused=True)

    found = hub.call("GET", "/todo")

    assert [i["title"]["text"] for i in found] == [
        "「个人」需要重新登录",
        "「过了」已经到期",
        "「今天」今天到期",
        "「明天」明天到期",
        "「后天」2 天后到期",
    ]
    assert found[0]["action"] == "relogin" and found[0]["refs"]["account_id"] == str(lost)
    assert found[0]["detail"] is None  # it would only say the same again
    assert {i["action"] for i in found[1:]} == {"look"}


def test_a_proxy_about_to_end(hub: Hub) -> None:
    today = utcnow().date()
    for name, days in (("还早", 9), ("过了", -1), ("快了", 2)):
        hub.account(name, proxy_id=proxy(hub, name, state="ok", expires_on=today + timedelta(days=days)))
    proxy(hub, "没人用", state="ok", expires_on=today)
    hub.account("丁", proxy_id=proxy(hub, "坏了", state="down", expires_on=today))

    found = hub.call("GET", "/todo")
    # One that is down is said once: that it ends as well changes nothing about what to do.
    assert [i["title"]["text"] for i in found] == [
        "代理「坏了」连不上了",
        "「过了」已经到期",
        "「快了」2 天后到期",
    ]
    assert found[1]["kind"] == "expiring" and found[1]["refs"]["proxy_id"] and found[1]["action"] == "look"


def test_what_is_settled_is_read_and_told_again_next_time(hub: Hub) -> None:
    account = hub.account("个人")

    def becomes(status: accounts.AccountStatus) -> None:
        with hub.session() as session:
            accounts.set_status(session, session.get_one(Account, account), status)

    def unread() -> int:
        return hub.call("GET", "/notifications")["unread"]

    becomes(accounts.AccountStatus.NEEDS_LOGIN)
    [told] = hub.call("GET", "/notifications")["items"]
    assert told["matter"] == hub.call("GET", "/todo")[0]["id"]  # the panel does not say it twice
    becomes(accounts.AccountStatus.OK)
    assert unread() == 0 and hub.call("GET", "/todo") == []
    becomes(accounts.AccountStatus.NEEDS_LOGIN)
    assert unread() == 1


def test_a_sign_in_that_was_moved_waits_for_its_owner(hub: Hub) -> None:
    first, second = hub.account("个人"), hub.account("工作")
    now = utcnow()

    def move(state: str, *who: uuid.UUID, until: timedelta = timedelta(hours=1)) -> uuid.UUID:
        with hub.session() as session:
            me = session.scalars(select(User.id)).one()
            row = SignInMove(workspace_id=hub.ws, started_by=me, state=state, use_until=now + until)
            row.items = [
                SignInMoveItem(
                    workspace_id=hub.ws,
                    number=n,
                    account_id=a,
                    name=f"账号 {n}",
                    provider=TOOL,
                    state="packed",
                )
                for n, a in enumerate(who)
            ]
            session.add(row)
            session.flush()
            return row.id

    one = move("away", first)
    waiting = move("ready", first)  # the file was not fetched yet
    item, still = hub.call("GET", "/todo")
    assert still["title"]["text"] == "「账号 0」的登录收好了，还没有搬走" and still["action"] == "finish_move"
    assert still["detail"]["code"] == "todo_moving_ends" and still["refs"]["move_id"] == str(waiting)
    assert item["title"]["text"] == "「账号 0」的登录搬走了，那边能用了吗" and item["action"] == "finish_move"
    assert item["detail"]["code"] == "todo_moved_until" and item["refs"]["move_id"] == str(one)
    move("away", first, second, until=timedelta(hours=-1))
    several = hub.call("GET", "/todo")[-1]
    assert several["title"]["params"] == {"count": 2} and several["detail"]["code"] == "todo_moved_back"

    # Here it says "signed in elsewhere": that was wanted and is no task.
    with hub.session() as session:
        why = reason("signed_in_elsewhere", date="2026-12-28")
        accounts.set_status(session, session.get_one(Account, first), accounts.AccountStatus.NEEDS_LOGIN, why)
    assert {i["kind"] for i in hub.call("GET", "/todo")} == {"moved"}


def test_a_pool_asks_and_the_answer_settles_it(hub: Hub) -> None:
    computer = hub.computer()
    before, after = hub.account("甲", computer=computer), hub.account("乙", computer=computer)
    body = {"name": "日常", "provider": TOOL, "account_ids": [str(before), str(after)], "on_low": "ask"}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    with hub.session() as session:
        session.add(
            PoolSuggestion(
                pool_id=uuid.UUID(pool),
                workspace_id=hub.ws,
                from_account_id=before,
                to_account_id=after,
                instance_ids=[],
                reason=reason("todo_on_computer", device="x"),
            )
        )

    [item] = hub.call("GET", "/todo")
    assert item["id"] == f"switch:{pool}" and item["title"]["text"] == "「甲」要不要换成「乙」"
    assert item["action"] == "accept_switch" and item["refs"]["pool_id"] == pool

    hub.call("POST", f"/pools/{pool}/suggestion", json={"accept": True})
    assert hub.call("GET", "/todo") == []


def test_only_what_the_person_can_do_something_about(hub: Hub) -> None:
    down = proxy(hub, "东京", state="down")
    hub.account("甲", proxy_id=down, expires_on=utcnow().date())
    window(hub, hub.computer())
    assert len(hub.call("GET", "/todo")) == 3

    for role, count in (("viewer", 0), ("member", 1)):
        add_member(hub.app, hub.workspace_id, f"{role}@example.com", role)
        login_as(hub.client, f"{role}@example.com")
        assert len(hub.call("GET", "/todo")) == count
    login_owner(hub.client)


def test_a_seat_waits_until_somebody_says_it_was_removed_at_the_vendor(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    [member] = [m for m in hub.call("GET", "/members") if m["email"] == "member@example.com"]
    seat = hub.call("POST", "/team/seats", status=201, json={"provider": TOOL, "name": "Team", "places": 3})
    given = {"kind": "seat", "target_id": seat["id"], "user_id": member["user_id"], "shared": True}
    hub.call("PUT", "/team/shares", status=204, json=given)
    assert hub.call("GET", "/todo") == []
    hub.call("DELETE", f"/members/{member['user_id']}")

    [item] = hub.call("GET", "/todo")

    assert item["title"]["code"] == "todo_seat" and "OpenAI" in item["title"]["text"]
    assert item["detail"]["params"] == {"email": "member@example.com"}
    assert (item["kind"], item["action"]) == ("seat", "done") and item["url"].startswith("https://")
    removal = item["refs"]["removal_id"]
    assert item["id"] == f"seat:{removal}"
    add_member(hub.app, hub.workspace_id, "admin@example.com", "admin")
    add_member(hub.app, hub.workspace_id, "other@example.com", "member")
    login_as(hub.client, "other@example.com")
    assert hub.call("GET", "/todo") == [], "not a matter for somebody who does not look after the team"
    login_as(hub.client, "admin@example.com")
    hub.call("POST", f"/team/seats/removed/{removal}", status=204)
    assert hub.call("GET", "/todo") == []
