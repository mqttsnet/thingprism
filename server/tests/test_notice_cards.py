"""What a notification shows: who it is about, one line, and what one can do. Every kind is brought about the
way it happens, so that a line never claims what the server does not know."""

# ruff: noqa: F401, F811 - ``windows`` and ``member`` are fixtures

import json
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.modules.accounts import expiring
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.devices.models import Device
from thingprism.modules.instances import telling, temporary
from thingprism.modules.instances.models import Instance
from thingprism.modules.notifications import service
from thingprism.modules.notifications.models import Notification
from thingprism.modules.notifications.schemas import NAME_MOST, Card, Category
from thingprism.modules.proxies import checks
from thingprism.modules.proxies import expiring as proxies_expiring
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.usage import service as usage

from .conftest import OWNER, add_member, login_as
from .fakes import note
from .hub import KEY_PROVIDER, OTHER_TOOL, TOOL, Hub
from .test_pools import FakeWindows, make, review, windows
from .test_team import Person, member, owner_id, spend
from .test_todo import proxy, window
from .together import at_once, meeting, person, statuses


def notices(hub: Hub, category: str = "", client: TestClient | None = None) -> list[dict[str, Any]]:
    query = f"?category={category}" if category else ""
    return hub.call("GET", f"/notifications{query}", client=client)["items"]


def said(card: dict[str, Any]) -> dict[str, Any]:
    """The card without what is empty, its line as its text."""
    kept = {key: value for key, value in card.items() if value not in (None, "", [])}
    kept["line"] = card["line"]["text"]
    if card["actions"]:
        kept["actions"] = [(a["do"], a["name"]) if a["name"] else a["do"] for a in card["actions"]]
    return kept


def shown(hub: Hub, category: str, client: TestClient | None = None) -> dict[str, Any]:
    """The card of the newest one of its kind."""
    return said(notices(hub, category, client)[0]["card"])


def at(moment: str) -> str:
    """A moment inside a line."""
    return moment.replace("Z", "+00:00")


# ---------------------------------------------------------------- windows


def test_a_window_that_waits_and_one_that_is_done(hub: Hub) -> None:
    here, there = hub.computer(), hub.computer("公司 Mac", embedded=False)
    me = owner_id(hub)
    account = hub.account("主力", provider=OTHER_TOOL, computer=here, owner_id=me, color="4")
    mine = {"created_by": me, "provider": OTHER_TOOL, "active_account_id": account}

    def goes(row_id: uuid.UUID, was: telling.Before) -> None:
        with hub.session() as session:
            telling.changed(session, session.get_one(Instance, row_id), was)

    def window_of(name: str, computer: Any, **values: Any) -> uuid.UUID:
        with hub.session() as session:
            row = Instance(
                workspace_id=hub.ws, name=name, device_id=computer.id, working_dir="/work", open_mode="cli",
                **mine | values,
            )  # fmt: skip
            session.add(row)
            session.flush()
            return row.id

    waits = window_of("手机端", here, state="waiting")
    goes(waits, telling.Before("running", "busy"))
    about = {"kind": "window", "name": "手机端", "account": "主力", "provider": OTHER_TOOL, "color": "4"}
    assert shown(hub, "waiting") == about | {
        "line": "停下来等你批准，批准后接着做",
        "actions": ["approve"],
    }
    [todo] = hub.call("GET", "/todo")
    assert said(todo["card"]) == shown(hub, "waiting"), "the to-do and the notice say the same"

    goes(window_of("桌面版", there, state="waiting"), telling.Before("running", "busy"))
    assert shown(hub, "waiting")["line"] == "在「公司 Mac」上等你批准，批准后接着做"

    done = window_of("商城后端", here, state="running", activity="idle")
    for took, line in ((6, "做完了，用了 6 分钟"), (80, "做完了，用了 1 小时 20 分")):
        telling._busy_since[done] = utcnow() - timedelta(minutes=took)
        goes(done, telling.Before("running", "busy"))
        assert shown(hub, "finished") == about | {
            "name": "商城后端",
            "line": line,
            "actions": ["see_result"],
        }


def test_somebody_elses_account_is_not_named(hub: Hub, member: Person) -> None:
    """A window that runs with an account of another member: that it waits is told, not with whose account."""
    computer = hub.computer()
    account = hub.account("老板的号", computer=computer, owner_id=owner_id(hub))
    row_id = window(hub, computer, "商城后端", created_by=member.id, active_account_id=account)
    with hub.session() as session:
        telling.changed(session, session.get_one(Instance, row_id), telling.Before("running", "busy"))
    answer = notices(hub, "waiting", member.client)
    assert "account" not in said(answer[0]["card"]) and "老板的号" not in json.dumps(
        answer, ensure_ascii=False
    )
    assert notices(hub, "waiting") == [], "and nobody else hears of it"


def test_a_temporary_window_and_a_lost_computer(hub: Hub) -> None:
    me, there = owner_id(hub), hub.computer("书房", embedded=False)
    with hub.session() as session:
        for name in ("甲", "乙"):
            session.add(
                Instance(workspace_id=hub.ws, name=name, provider=TOOL, device_id=there.id, working_dir="/w",
                         open_mode="cli", state="running", created_by=me)
            )  # fmt: skip
        session.flush()
        telling.lost_computers(session, utcnow() + timedelta(minutes=5))
    assert shown(hub, "computer_lost") == {
        "kind": "computer", "name": "书房", "line": "连不上了，上面还开着 2 个窗口", "actions": ["look"],
    }  # fmt: skip
    window(
        hub, there, "试一试", state="stopped", temporary=True, created_by=me,
        created_at=utcnow() - timedelta(days=6, hours=2),
    )  # fmt: skip
    with hub.session() as session:
        temporary.tidy(session, utcnow())
    assert shown(hub, "temporary_window") == {
        "kind": "window", "name": "试一试", "provider": TOOL,
        "line": "里面的文件明天删除，想留下就存到文件夹", "actions": ["keep_files"],
    }  # fmt: skip


# ---------------------------------------------------------------- accounts


def test_what_an_account_has_left(hub: Hub) -> None:
    account = hub.account("公司", color="2")
    about = {"kind": "account", "name": "公司", "provider": TOOL, "color": "2"}
    hub.quota(account, 90, 70)
    now = utcnow()
    hub.quota(account, 12, 70, at=now)
    [low] = notices(hub, "quota_low")
    back = (now + timedelta(hours=3)).isoformat()
    assert said(low["card"]) == about | {"left": 12, "line": f"还剩 12%，{back}恢复"}
    assert low["card"]["line"]["params"] == {"left": 12, "at": back}, "a moment, for the page to count down"

    hub.quota(account, 0, 70)
    hub.quota(account, 100, 70)
    assert shown(hub, "quota_back") == about | {"left": 70, "line": "额度恢复了，现在就能接着用"}


def test_when_it_comes_back_is_said_only_when_it_is_known(hub: Hub) -> None:
    account = hub.account("公司")
    hub.quota(account, 12, five_resets=None)
    assert shown(hub, "quota_low")["line"] == "还剩 12%"
    with hub.session() as session:
        row = session.get_one(Account, account)
        assert accounts.cards.low(session, row, reason("used_up")).line.text == "还剩 12%", "what is known"
    now = utcnow()
    hub.quota(account, 0, 0, at=now)  # both at zero: the later one counts
    with hub.session() as session:
        line = accounts.cards.low(session, session.get_one(Account, account), None).line
    assert line.params == {"at": (now + timedelta(days=4)).isoformat()} and line.code == "line_used_up_until"
    hub.quota(account, 0, 0, at=now, week_resets=None)
    with hub.session() as session:
        assert accounts.cards.low(session, session.get_one(Account, account), None).line.text == "额度用完了"


def test_a_new_period_runs_low_anew(hub: Hub) -> None:
    """Told once in a period, also when it was put away. After the reset it is another matter."""
    account = hub.account("公司")
    hub.quota(account, 90)
    for left in (15, 12, 9):
        hub.quota(account, left)
    [first] = notices(hub, "quota_low")
    hub.call("DELETE", f"/notifications/{first['id']}", status=204)
    hub.quota(account, 5)
    assert notices(hub, "quota_low") == [], "put away, and still the same shortage"
    hub.quota(account, 14)
    hub.quota(account, 4)
    assert notices(hub, "quota_low") == [], "a number that moves a little is no new period"
    hub.quota(account, 100)
    hub.quota(account, 10)
    [again] = notices(hub, "quota_low")
    assert again["id"] != first["id"] and not again["read"]


def test_a_lost_sign_in(hub: Hub) -> None:
    signed_in, key = hub.account("设计", provider=OTHER_TOOL), hub.account("中转", provider=KEY_PROVIDER)

    def set_to(account: uuid.UUID, status: AccountStatus) -> None:
        with hub.session() as session:
            accounts.set_status(session, session.get_one(Account, account), status)

    set_to(signed_in, AccountStatus.NEEDS_LOGIN)
    card = shown(hub, "sign_in_needed")
    assert (card["line"], card["actions"]) == ("登录过期了，重新登录后接着用", ["relogin"])
    [todo] = hub.call("GET", "/todo")
    assert said(todo["card"]) == card
    set_to(key, AccountStatus.NEEDS_LOGIN)
    card = shown(hub, "sign_in_needed")
    assert (card["line"], card["actions"]) == ("API Key 不能用了，换一个后接着用", ["replace_key"])

    # Put away, it is not told again at the next try; the next time it is lost it is.
    [_, first] = notices(hub, "sign_in_needed")
    hub.call("DELETE", f"/notifications/{first['id']}", status=204)
    set_to(signed_in, AccountStatus.NEEDS_LOGIN)
    assert len(notices(hub, "sign_in_needed")) == 1
    set_to(signed_in, AccountStatus.OK)
    set_to(signed_in, AccountStatus.NEEDS_LOGIN)
    assert [n["card"]["name"] for n in notices(hub, "sign_in_needed")] == ["设计", "中转"]


@pytest.mark.parametrize(
    ("days", "line"),
    [
        (5, "5 天后到期，记得续费"),
        (1, "明天到期，记得续费"),
        (0, "今天到期，记得续费"),
        (-1, "已经到期，续费后改一下到期日就能接着用"),
    ],
)
def test_the_end_of_what_was_paid_for(hub: Hub, days: int, line: str) -> None:
    now = utcnow()
    ends = now.date() + timedelta(days=days)
    hub.account("公司", expires_on=ends)
    with hub.session() as session:
        expiring.tell(session, now)
    assert (shown(hub, "sign_in_needed")["line"], shown(hub, "sign_in_needed")["actions"]) == (line, ["look"])
    # Put away, the next round does not bring it back.
    hub.call("DELETE", f"/notifications/{notices(hub)[0]['id']}", status=204)
    with hub.session() as session:
        expiring.tell(session, now)
    assert notices(hub) == []


# ---------------------------------------------------------------- pools


def test_a_pool_asks_and_the_buttons_say_what_happens(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("公司", color="2"), hub.account("个人")
    now = utcnow()
    hub.quota(low, 9, 80, at=now)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good])
    windows.start("一", pool["id"], low)
    review(hub)
    back = (now + timedelta(hours=3)).isoformat()
    card = {
        "kind": "account", "name": "公司", "provider": TOOL, "color": "2", "left": 9,
        "line": f"还剩 9%，{back}恢复", "actions": [("accept_switch", "个人"), "decline_switch"],
    }  # fmt: skip
    assert shown(hub, "waiting") == card
    [todo] = hub.call("GET", "/todo")
    assert said(todo["card"]) == card and todo["action"] == card["actions"][0][0]

    hub.call("POST", f"/pools/{pool['id']}/suggestion", json={"accept": True})
    assert notices(hub, "waiting")[0]["card"]["actions"] == [], "answered: nothing left to press"


def test_two_answers_at_once_are_one(app: FastAPI, hub: Hub, windows: FakeWindows) -> None:
    """The same button on two computers, or on the phone and in the notification: the first one counts."""
    low, good = hub.account("公司"), hub.account("个人")
    hub.quota(low, 9, 80)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good])
    windows.start("一", pool["id"], low)
    review(hub)
    path = f"/api/workspaces/{hub.workspace_id}/pools/{pool['id']}/suggestion"
    one, other = person(app), person(app)
    with meeting(app, at="pool_suggestions"):
        answers = at_once(
            lambda: one.post(path, json={"accept": True}), lambda: other.post(path, json={"accept": True})
        )
    assert statuses(answers) == [200, 404] and windows.switched == [("一", good, False)]
    late = next(a for a in answers if a.status_code == 404).json()["error"]["code"]
    assert late == "pool_suggestion_gone"


@pytest.mark.parametrize(
    ("left", "line"), [(9, "「公司」快用完，已换到「个人」"), (0, "「公司」用完了，已换到「个人」")]
)
def test_a_pool_switches_by_itself(hub: Hub, windows: FakeWindows, left: int, line: str) -> None:
    low, good = hub.account("公司"), hub.account("个人")
    hub.quota(low, left, 80)
    hub.quota(good, 90, 90)
    pool = make(hub, [low, good], on_low="auto")
    windows.start("一", pool["id"], low)
    review(hub)
    assert shown(hub, "account_switched") == {"kind": "switch", "name": "主力池", "line": line}


@pytest.mark.parametrize(
    ("when_empty", "known", "line"),
    [
        ("wait", True, "账号都用完了，最早{at}恢复"),
        ("stop", True, "账号都用完了，窗口先停下，最早{at}恢复"),
        ("wait", False, "没有能用的账号了"),
        ("stop", False, "没有能用的账号了，窗口先停下"),
    ],
)
def test_a_pool_with_nothing_left(
    hub: Hub, windows: FakeWindows, when_empty: str, known: bool, line: str
) -> None:
    account, now = hub.account("公司"), utcnow()
    if known:
        hub.quota(account, 0, 50, at=now, five_resets=timedelta(hours=2))
    pool = make(hub, [account], on_low="auto", when_empty=when_empty)
    windows.start("一", pool["id"], account)
    if not known:
        with hub.session() as session:
            accounts.set_status(session, session.get_one(Account, account), AccountStatus.NEEDS_LOGIN)
    review(hub)
    back = (now + timedelta(hours=2)).isoformat()
    assert shown(hub, "all_used_up") == {
        "kind": "pool", "name": "主力池", "line": line.replace("{at}", back), "actions": ["look"],
    }  # fmt: skip


def test_a_pool_that_only_tells(hub: Hub, windows: FakeWindows) -> None:
    low, good = hub.account("公司"), hub.account("个人")
    pool = make(hub, [low, good], on_low="tell")
    hub.quota(low, 80, 4, week_resets=None)
    hub.quota(good, 90, 90)
    windows.start("一", pool["id"], low)
    review(hub)
    card = shown(hub, "quota_low")
    assert (card["line"], card["left"], card["actions"]) == ("还剩 4%", 4, ["choose_account"])


# ---------------------------------------------------------------- proxies


def test_a_proxy_and_the_accounts_behind_it(hub: Hub) -> None:
    lonely, used, backed = proxy(hub, "没人用"), proxy(hub, "洛杉矶 2"), proxy(hub, "东京")
    spare = proxy(hub, "备用", state="ok", exit_country="JP", exit_ip="203.0.113.9")
    for n in range(3):
        hub.account(f"号 {n}", proxy_id=used)
    hub.account("另一个", proxy_id=backed)
    with hub.session() as session:
        row = session.get_one(Proxy, backed)
        row.on_down, row.backup_id, row.exit_country = "backup", spare, "JP"

    def goes_down(proxy_id: uuid.UUID) -> dict[str, Any]:
        with hub.session() as session:
            row = session.get_one(Proxy, proxy_id)
            row.state = "down"
            checks._tell(session, row, "went_down", None)
        return shown(hub, "proxy_problem")

    about = {"kind": "proxy", "actions": ["change_proxy"]}
    assert goes_down(lonely) == about | {"name": "没人用", "line": "连不上，没有账号在用它"}
    card = about | {"name": "洛杉矶 2", "line": "连不上，3 个账号先停着，不会直连"}
    assert goes_down(used) == card
    assert goes_down(backed) == about | {"name": "东京", "line": "连不上，1 个账号先走备用的「备用」"}
    todos = {t["card"]["name"]: said(t["card"]) for t in hub.call("GET", "/todo")}
    assert todos["洛杉矶 2"] == card


def test_a_proxy_that_comes_out_elsewhere(hub: Hub) -> None:
    moved = proxy(
        hub,
        "洛杉矶 2",
        state="changed",
        exit_country="US",
        pending_exit={"ip": "203.0.113.8", "country": "JP"},
    )
    hub.account("公司", proxy_id=moved)

    def tell(before: str | None) -> dict[str, Any]:
        with hub.session() as session:
            yesterday = utcnow() - timedelta(days=1)
            session.execute(update(Notification).values(created_at=yesterday, settled_at=yesterday))
            checks._tell(session, session.get_one(Proxy, moved), "exit_moved", before)
        return shown(hub, "proxy_problem")

    card = tell("US")
    assert card["line"] == "出口从US换到了JP，确认前 1 个账号先停着" and card["actions"] == ["check_exit"]
    [todo] = hub.call("GET", "/todo")
    assert said(todo["card"]) == card
    assert tell(None)["line"] == "出口换了国家，确认前 1 个账号先停着", "from where nobody knows"


def test_a_proxy_about_to_end_and_one_with_a_poor_name(hub: Hub) -> None:
    ends = proxy(hub, "洛杉矶 2", expires_on=utcnow().date() + timedelta(days=1), exit_ip="203.0.113.7")
    hub.account("公司", proxy_id=ends)
    with hub.session() as session:
        proxies_expiring.tell(session, utcnow())
    assert shown(hub, "proxy_problem")["line"] == "明天到期，记得续费"
    with hub.session() as session:
        session.execute(update(Notification).values(settled_at=utcnow()))
        checks._warn(session, "203.0.113.7", "proxycheck", 20)
    line = shown(hub, "proxy_problem")["line"]
    assert "只给它的出口 20 分" in line and "低于你设的" in line


# ---------------------------------------------------------------- people


@pytest.mark.parametrize(
    ("at_limit", "near", "out"),
    [
        ("stop", "这个月用了 80%，用完要等下个月 1 日", "这个月用完了，下个月 1 日恢复"),
        ("tell", "这个月用了 80%，用完也能接着用", "这个月用完了，还能接着用"),
    ],
)
def test_the_limit_of_a_member(hub: Hub, member: Person, at_limit: str, near: str, out: str) -> None:
    hub.call("PUT", "/team/settings", json={"member_tokens": 1000, "at_limit": at_limit})
    spend(hub, member, 800, "a")
    hub.with_session(lambda s: usage.tell(s, utcnow()))
    assert shown(hub, "member_limit", member.client) == {"kind": "usage", "left": 20, "line": near}
    theirs = shown(hub, "member_limit")
    assert theirs["kind"] == "person" and theirs["name"] and theirs["actions"] == ["change_limit"]
    assert (theirs["left"], theirs["line"]) == (20, near)
    spend(hub, member, 300, "b")
    hub.with_session(lambda s: usage.tell(s, utcnow()))
    assert shown(hub, "member_limit", member.client) == {"kind": "usage", "left": 0, "line": out}


@pytest.mark.parametrize(
    ("at_limit", "out"), [("stop", "这个月用完了，下个月 1 日恢复"), ("tell", "这个月用完了，还能接着用")]
)
def test_the_budget_of_a_group(hub: Hub, member: Person, at_limit: str, out: str) -> None:
    hub.call("PUT", "/team/settings", json={"member_tokens": None, "at_limit": at_limit})
    body = {"name": "研发", "monthly_tokens": 1000, "member_ids": [str(member.id)]}
    group = hub.call("POST", "/team/groups", status=201, json=body)
    about = {"kind": "group", "name": "研发", "actions": ["change_limit"]}
    spend(hub, member, 840, "a")
    hub.with_session(lambda s: usage.tell(s, utcnow()))
    near = {"stop": "用完要等下个月 1 日", "tell": "用完也能接着用"}[at_limit]
    assert shown(hub, "member_limit") == about | {"left": 16, "line": f"这个月用了 84%，{near}"}
    spend(hub, member, 200, "b")
    hub.with_session(lambda s: usage.tell(s, utcnow()))
    assert shown(hub, "member_limit") == about | {"left": 0, "line": out}
    assert notices(hub, "member_limit", member.client) == [], "they learn it when they are stopped"
    hub.call("DELETE", f"/team/groups/{group['id']}", status=204)
    assert all(n["read"] and not n["card"]["actions"] for n in notices(hub, "member_limit"))


def test_somebody_joins(app: FastAPI, hub: Hub) -> None:
    invited = hub.call("POST", "/invitations", status=201, json={"role": "member"})
    body = {"email": "new@example.com", "display_name": "小林", "password": "new member password"}
    answer = TestClient(app).post(f"/api/invitations/{invited['token']}/accept", json=body)
    assert answer.status_code == 200, answer.text
    assert shown(hub, "member_joined") == {
        "kind": "person", "name": "小林", "line": "接受邀请加入了，角色是成员",
    }  # fmt: skip


def test_a_new_role(app: FastAPI, hub: Hub, member: Person) -> None:
    hub.call("PATCH", f"/members/{member.id}", json={"role": "viewer"})
    [told] = notices(hub, "membership", member.client)
    owner = OWNER["display_name"]
    assert told["card"]["kind"] == "workspace" and told["card"]["actions"] == []
    assert told["card"]["line"]["text"] == f"{owner} 把你的角色改成了只读"
    assert told["card"]["line"]["params"]["role"] == "@role_viewer", "a word, for the reader's language"


# ---------------------------------------------------------------- old ones, gone ones, long ones


def test_one_from_before_is_shown_by_its_sentence(hub: Hub) -> None:
    with hub.session() as session:
        service.notify(session, hub.ws, [owner_id(hub)], Category.QUOTA_LOW, title=note("「公司」只剩 12%"))
    [old] = notices(hub)
    assert (old["card"], old["title"]) == (None, "「公司」只剩 12%")
    # A card from a version that knew more than this one is as good as none; the list still opens.
    with hub.session() as session:
        odd = json.dumps({"kind": "from_tomorrow", "line": {"code": "x", "text": "x"}})
        session.execute(text("UPDATE notifications SET card = :odd"), {"odd": odd})
    [old] = notices(hub)
    assert (old["card"], old["title"]) == (None, "「公司」只剩 12%")


def test_the_account_was_deleted(hub: Hub) -> None:
    """Its name still says what it was about, and there is nothing to press any more."""
    account = hub.account("公司")
    with hub.session() as session:
        accounts.set_status(session, session.get_one(Account, account), AccountStatus.NEEDS_LOGIN)
    hub.quota(account, 90)
    hub.quota(account, 3)
    hub.call("DELETE", f"/accounts/{account}", status=204)
    found = {n["category"]: n for n in notices(hub)}
    assert {n["card"]["name"] for n in found.values()} == {"公司"}
    assert all(n["read"] and n["card"]["actions"] == [] for n in found.values())
    assert hub.call("GET", "/todo") == []


def test_a_very_long_name_is_cut_and_keeps_nothing_away(hub: Hub) -> None:
    card = Card(kind="workspace", name="长" * 500, account="号" * 500, line=note("好"))
    assert len(card.name) == len(card.account or "") == NAME_MOST
    with hub.session() as session:
        service.notify(
            session, hub.ws, [owner_id(hub)], Category.MEMBERSHIP, title=note("长" * 500), card=card
        )
    assert notices(hub)[0]["card"]["name"] == "长" * NAME_MOST


# ---------------------------------------------------------------- putting away


def tell(hub: Hub, words: str, **more: Any) -> None:
    with hub.session() as session:
        service.notify(session, hub.ws, [owner_id(hub)], Category.PROXY_PROBLEM, title=note(words), **more)


def test_what_was_put_away_is_gone_and_not_counted(hub: Hub) -> None:
    for words in ("一", "二", "三"):
        tell(hub, words)
    newest = notices(hub)[0]["id"]
    tell(hub, "刚来的")
    assert hub.call("POST", "/notifications/clear", json={"up_to": newest}) == {"unread": 1}
    assert [n["title"] for n in notices(hub)] == ["刚来的"], "what came in meanwhile was not seen yet"
    last = notices(hub)[0]["id"]
    for _ in range(2):  # here, and on another computer
        hub.call("DELETE", f"/notifications/{last}", status=204)
    pulse = hub.call("POST", "/notifications/pulse", json={})
    assert notices(hub) == [] and pulse["unread"] == 0
    assert hub.refused("DELETE", f"/notifications/{uuid.uuid4()}")["code"] == "notification_not_found"


def test_only_ones_own_are_put_away(hub: Hub, member: Person) -> None:
    tell(hub, "给所有者的")
    mine = notices(hub)[0]["id"]
    assert member.refused("DELETE", f"/notifications/{mine}")["code"] == "notification_not_found"
    member.call("POST", "/notifications/clear", json={"up_to": mine})
    assert len(notices(hub)) == 1


def test_put_away_on_one_computer_it_goes_on_the_others(hub: Hub) -> None:
    def look(place: uuid.UUID, after: str) -> dict[str, Any]:
        here = {"id": str(place), "kind": "desktop", "idle_seconds": 0, "in_front": False, "can_show": True}
        return hub.call("POST", "/notifications/pulse", json={"after": after, "place": here})

    hub.call("PUT", "/notifications/preferences", json={"everywhere": True})
    desk, laptop, before = uuid.uuid4(), uuid.uuid4(), str(uuid.UUID(int=0))
    tell(hub, "代理连不上")
    assert [len(look(place, before)["pop_up"]) for place in (desk, laptop)] == [1, 1]
    one = notices(hub)[0]["id"]
    hub.call("DELETE", f"/notifications/{one}", status=204)
    assert look(laptop, before)["settled"] == [one]


def test_what_was_put_away_does_not_stay_for_ever(hub: Hub) -> None:
    tell(hub, "一", matter="proxy:1")
    hub.call("DELETE", f"/notifications/{notices(hub)[0]['id']}", status=204)
    tell(hub, "一", matter="proxy:1")
    assert notices(hub) == [], "still the same matter"
    now = utcnow()
    with hub.session() as session:
        assert service.prune(session, now + service.KEEP_READ - timedelta(days=1)) == 0
        assert service.prune(session, now + service.KEEP_READ + timedelta(days=1)) == 1
        assert session.scalars(select(Notification)).all() == []
