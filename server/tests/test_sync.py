"""One list on two computers (modules/sync): two installations, each with its own database, hand each other
the box. What is in it, and that both end up with the same, whoever changed what."""

import random
import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.integrations.llm import Model
from thingprism.integrations.sync.book import Book
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.audit.models import AuditEvent
from thingprism.modules.gateway import catalog
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing.models import SeatPlan, Share
from thingprism.modules.sync import taking
from thingprism.modules.sync.kept import Kept

from .hub import GOOD_KEY, OTHER_TOOL, TOOL
from .together import at_once
from .two import VAULT, Installation, new_book, one_more_app, set_up

OTP = "JBSWY3DPEHPK3PXP"
OTHER_KEY = "sk-other-0123456789abcdef"


@pytest.fixture(scope="session")
def other_app(tmp_path_factory: pytest.TempPathFactory) -> FastAPI:
    return one_more_app(tmp_path_factory.mktemp("other"))


@pytest.fixture
def pair(app: FastAPI, client: TestClient, workspace_id: str, other_app: FastAPI) -> Iterator[Any]:
    with set_up(other_app) as (there, workspace):
        app.state.proxy_monitor.probe = other_app.state.proxy_monitor.probe
        yield Installation(app, client, workspace_id), Installation(other_app, there, workspace)


Pair = tuple[Installation, Installation]


def begin(a: Installation, b: Installation) -> Book:
    """A is the first computer, B joins."""
    return a.look(b.look(a.look(first=True), first=True))


def later(box: Book) -> str:
    """A stamp of a third computer that has seen all of it."""
    last = box.last()
    return f"{last[:12]}{int(last[12:16], 16) + 1:04x}{'c' * 8}"


def together(a: Installation, b: Installation, box: Book) -> Book:
    """Until nothing is new to anybody."""
    for _ in range(3):
        box = b.look(a.look(box))
    assert a.look(box) == box and a.kept.book == b.kept.book
    return box


def full(a: Installation) -> None:
    """A list with something of everything."""
    main = a.add_proxy()
    spare = a.add_proxy("东京", host="jp.example.com", password="proxy-secret-2")
    a.call("PATCH", f"/proxies/{main}", json={"on_down": "backup", "backup_id": spare})
    one = a.add(
        "工作",
        proxy_id=uuid.UUID(main),
        color="3",
        tags=["客户", "重要"],
        note="月底续费",
        timezone="Asia/Tokyo",
    )
    a.add(
        "工作",
        provider=OTHER_TOOL,
        identity_id=one,
        proxy_id=uuid.UUID(main),
        color="3",
        tags=["客户", "重要"],
        note="月底续费",
    )
    two = a.add("个人", color="h200")
    three = a.add_key("网关用")
    a.add_pool("日常", two, one, strategy="order", limit_week=12)
    a.add_pool("接口", three, use="gateway", provider=None)


# ---------------------------------------------------------------- the same on both


def test_an_empty_computer_gets_the_whole_list(pair: Pair) -> None:
    a, b = pair
    full(a)
    box = together(a, b, begin(a, b))
    assert b.shown() == a.shown() and len(b.shown()["accounts"]) == 3
    assert b.shown()["pools"]["日常"] == ("launch", "order", 12, ["个人", "工作"])
    assert b.shown()["proxies"]["新加坡"][-1] == "backup"
    with b.app.state.session_factory() as session:
        secrets = [
            accounts.proxies.endpoint_of(p, b.app.state.secret_box).password
            for p in session.scalars(select(Proxy))
        ]
    assert sorted(secrets, key=str) == ["proxy-secret-1", "proxy-secret-2"]
    row = b.named("工作")
    assert (row.status, row.status_reason and row.status_reason.code) == ("needs_login", "never_signed_in")
    assert b.call("GET", f"/accounts/{row.id}")["timezone"] == "Asia/Tokyo"
    assert not any(r.owner_id != b.owner_id for r in b.rows() if r.kind == "tool")
    assert len(b.new_proxies) == 2 and not a.new_proxies
    assert b"proxy-secret-1" in box.dump() and GOOD_KEY.encode() not in box.dump()


def test_a_key_stays_where_it_is_until_somebody_wants_it_to_go_along(pair: Pair) -> None:
    a, b = pair
    a.add_key("网关用", base_url="https://api.example.com/v1")
    together(a, b, begin(a, b))
    row = b.named("网关用")
    assert row.secret_sealed is None and row.base_url == "https://api.example.com/v1"
    assert row.status_reason is not None and row.status_reason.code == "sync_key_needed"
    b.serve_keys()
    b.change("网关用", api_key=OTHER_KEY)
    box = together(a, b, a.kept.book)
    assert b.named("网关用").status == "unknown"
    assert all(k.encode() not in box.dump() for k in (GOOD_KEY, OTHER_KEY))
    with a.session() as session:
        assert accounts.secret(session, a.app.state.secret_box, a.named("网关用").id) == GOOD_KEY


@pytest.mark.parametrize("who", [0, 1])
def test_a_change_on_one_is_there_on_the_other(pair: Pair, who: int) -> None:
    a, b = pair
    full(a)
    box = together(a, b, begin(a, b))
    here, there = pair[who], pair[1 - who]
    here.change(
        "工作", name="客户甲", color="7", note="", tags=["重要", "新"], timezone="device", cli_timezone=True
    )
    proxy = next(p for p in here.call("GET", "/proxies") if p["name"] == "新加坡")
    here.call(
        "PATCH", f"/proxies/{proxy['id']}", json={"name": "狮城", "port": 2080, "password": "proxy-secret-9"}
    )
    pool = next(p for p in here.call("GET", "/pools") if p["name"] == "日常")
    here.call("PATCH", f"/pools/{pool['id']}", json={"name": "每天", "limit_week": 30})
    members = [
        {"account_id": m["account_id"], "backup": n == 0, "weight": n + 1}
        for n, m in enumerate(reversed(pool["members"]))
    ]
    here.call("PUT", f"/pools/{pool['id']}/members", json=members)
    box = together(a, b, there.look(here.look(box)))
    assert a.shown() == b.shown()
    assert there.shown()["accounts"]["客户甲"][:3] == ("7", ["新", "重要"], "")
    assert there.shown()["pools"]["每天"] == ("launch", "order", 30, ["个人", "客户甲"])
    assert there.shown()["proxies"]["狮城"][:2] == ("sg.example.com", 2080)
    row = there.call("GET", f"/accounts/{there.named('客户甲').id}")
    assert (row["timezone"], row["cli_timezone"]) == ("device", True)
    [other] = [p for p in there.call("GET", "/pools") if p["name"] == "每天"]
    assert [(m["backup"], m["weight"]) for m in other["members"]] == [(False, 2), (True, 1)]


def _typed(where: Installation, name: str) -> list[str]:
    return where.call("GET", f"/accounts/{where.named(name).id}/models")["typed"]


def _lists(where: Installation, name: str, *models: str) -> None:
    """The service gives its list, as the gateway asks for it once a day."""
    with where.session() as session:
        found = [Model(model, model) for model in models]
        catalog.store_list(session, where.ws, where.named(name).id, found)


def test_typed_names_of_models_go_along(pair: Pair) -> None:
    a, b = pair
    a.add_key("中转", provider="custom", base_url="https://relay.example.com/v1")
    a.change("中转", models=["one", "two"])
    box = together(a, b, begin(a, b))
    assert _typed(b, "中转") == ["one", "two"]
    b.change("中转", models=["three", "two"])
    box = together(a, b, a.look(b.look(box)))
    assert sorted(_typed(a, "中转")) == ["three", "two"]
    a.change("中转", models=[])
    together(a, b, b.look(a.look(box)))
    assert _typed(b, "中转") == []


def test_a_typed_name_that_one_computer_finds_in_the_list_stays_on_the_other(pair: Pair) -> None:
    """Nobody has taken it away: that computer only asked the service earlier."""
    a, b = pair
    a.add_key("中转", provider="custom", base_url="https://relay.example.com/v1")
    a.change("中转", models=["one", "two"])
    box = together(a, b, begin(a, b))
    _lists(b, "中转", "one", "other")
    assert _typed(b, "中转") == ["two"]
    box = together(a, b, a.look(b.look(box)))
    assert _typed(a, "中转") == ["one", "two"]
    a.change("中转", models=["one", "three"])
    box = together(a, b, b.look(a.look(box)))
    assert _typed(b, "中转") == ["three"] and _typed(a, "中转") == ["one", "three"]
    with b.session() as session:
        before = len(session.scalars(select(AuditEvent)).all())
    assert b.look(box) == box
    with b.session() as session:
        assert len(session.scalars(select(AuditEvent)).all()) == before, "the same again is no change"


@pytest.mark.parametrize("seed", range(12))
def test_typed_names_come_to_rest_whatever_the_services_list(pair: Pair, seed: int) -> None:
    rnd, names = random.Random(seed), ["one", "two", "three", "four"]
    a, b = pair
    a.add_key("中转", provider="custom", base_url="https://relay.example.com/v1")
    box, listed = begin(a, b), [set[str](), set[str]()]
    for _ in range(25):
        who = rnd.randrange(2)
        where = pair[who]
        match rnd.randrange(3):
            case 0:
                where.change("中转", models=rnd.sample(names, rnd.randrange(4)))
            case 1:
                listed[who] = set(rnd.sample(names, rnd.randrange(1, 4)))
                _lists(where, "中转", *listed[who])
            case _:
                box = where.look(box)
    box = together(a, b, box)
    [login] = [record for _, record in box.living("login")]
    wanted = set(login.get("models") or [])
    for where, there in zip(pair, listed, strict=True):
        assert wanted <= {*_typed(where, "中转"), *there}
        assert set(_typed(where, "中转")) <= wanted


def test_looking_again_changes_nothing(pair: Pair) -> None:
    a, b = pair
    full(a)
    box = together(a, b, begin(a, b))
    with b.session() as session:
        before = len(session.scalars(select(AuditEvent)).all())
    assert b.look() == b.look(box) == box and not b.kept.refused
    with b.session() as session:
        assert len(session.scalars(select(AuditEvent)).all()) == before


def test_what_belongs_to_one_computer_stays_there(pair: Pair) -> None:
    a, b = pair
    a.add("工作")
    box = together(a, b, begin(a, b))
    a.change("工作", paused=True)
    a.call("POST", f"/accounts/{a.named('工作').id}/default")
    assert a.look(box) == box
    row = b.named("工作")
    assert not row.paused and row.status == "needs_login" and a.named("工作").status == "ok"


def test_the_log_says_that_another_computer_did_it(pair: Pair) -> None:
    a, b = pair
    a.add("工作")
    box = together(a, b, begin(a, b))
    a.change("工作", name="甲")
    b.look(a.look(box))
    with b.session() as session:
        event = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())).first()
        assert event is not None and (event.action, event.via) == ("account.updated", "sync:")


# ---------------------------------------------------------------- the first meeting


def test_two_lists_become_one(pair: Pair) -> None:
    a, b = pair
    a.add("工作", email="me@example.com", identity_key="i1", color="3", tags=["客户"], note="A 的备注")
    a.add("只在 A", note="")
    a.add_key("OpenAI")
    pa = a.add_proxy("新加坡")
    b.add("我的", email="me@example.com", identity_key="i1", color="5", tags=["急"], note="B 的备注")
    b.add("只在 B", identity_key=None, proxy_id=uuid.UUID(b.add_proxy("狮城", password="another")))
    b.add_key("Key")
    b.add_pool("日常", b.named("我的").id)
    a.add_pool("日常", a.named("工作").id, strategy="turn")
    box = begin(a, b)
    assert a.kept.held == b.kept.held == {}
    box = together(a, b, box)
    assert a.shown() == b.shown()
    assert set(a.shown()["accounts"]) == {"工作", "只在 A", "只在 B", "OpenAI"}
    assert a.shown()["accounts"]["工作"][:3] == ("3", ["客户", "急"], "A 的备注")
    assert a.shown()["pools"] == {"日常": ("launch", "turn", 5, ["工作"])}
    assert set(a.shown()["proxies"]) == {"新加坡"} and a.shown()["accounts"]["只在 B"][3] == "新加坡"
    assert box.records[b.record("工作")].get("other:note")["v"] == "B 的备注"
    [proxy] = [r for _, r in box.living("proxy")]
    assert proxy.get("other:endpoint")["v"]["password"] == "another" and pa
    assert b.named("工作").status == "ok"  # it stays signed in where it was


def test_what_is_empty_there_is_filled_in(pair: Pair) -> None:
    a, b = pair
    a.add("工作", note="")
    b.add("工作", note="von B", proxy_id=uuid.UUID(b.add_proxy()), timezone="Asia/Tokyo")
    together(a, b, begin(a, b))
    assert a.shown() == b.shown() and a.shown()["accounts"]["工作"][2:4] == ("von B", "新加坡")
    assert a.call("GET", f"/accounts/{a.named('工作').id}")["timezone"] == "Asia/Tokyo"


def test_added_on_both_before_they_hear_of_it(pair: Pair) -> None:
    a, b = pair
    box = together(a, b, begin(a, b))
    a.add("A 的", identity_key="i1", email="me@example.com", note="von A")
    b.add("B 的", identity_key="i1", email="me@example.com", note="von B")
    a.add_proxy("A 的代理")
    b.add_proxy("B 的代理")
    box = a.look(b.look(a.look(box)))
    together(a, b, box)
    assert a.shown() == b.shown()
    assert list(a.shown()["accounts"]) == ["B 的"] and list(a.shown()["proxies"]) == ["B 的代理"]
    assert {a.named("B 的").status, b.named("B 的").status} == {"ok"}
    assert box.records[a.record("B 的")].get("other:note")["v"] == "von A"


ME = "me@example.com"


def test_two_workspaces_of_one_address_stay_two(pair: Pair) -> None:
    a, b = pair
    a.add("个人", identity_key="p1.w1", email=ME)
    b.add("我的", identity_key="p1.w1", email=ME)
    b.add("公司", identity_key="p1.w2", email=ME, vendor_workspace="某某公司")
    together(a, b, begin(a, b))
    assert a.shown() == b.shown() and a.names() == {"个人", "公司"}
    with a.session() as session:
        assert session.get_one(Account, a.named("公司").id).vendor_workspace == "某某公司"


def test_a_login_that_lacks_its_workspace_is_completed_or_left_alone(pair: Pair) -> None:
    a, b = pair
    a.add("旧", identity_key="p1", email=ME)
    b.add("新", identity_key="p1.w1", email=ME)
    box = together(a, b, begin(a, b))
    assert a.names() == b.names() == {"旧"}
    assert [login.get("identity") for _, login in box.living("login")] == ["p1.w1"]


def test_a_login_that_could_be_either_is_neither(pair: Pair) -> None:
    a, b = pair
    a.add("不知道", identity_key="p1", email=ME)
    b.add("个人", identity_key="p1.w1", email=ME)
    b.add("公司", identity_key="p1.w2", email=ME)
    box = together(a, b, begin(a, b))
    assert a.names() == b.names() == {"不知道", "个人", "公司"}
    with a.session() as session:  # the tool is updated and tells it: now there are two of the company's
        session.get_one(Account, a.named("不知道").id).identity_key = "p1.w2"
    together(a, b, a.look(b.look(a.look(box))))
    assert a.shown() == b.shown() and a.names() == {"不知道", "个人", "公司"}, (
        "nobody's sign-in is folded away"
    )


def test_two_with_the_same_key_on_purpose(pair: Pair) -> None:
    a, b = pair
    a.add_key("主")
    a.add_key("备")
    box = together(a, b, begin(a, b))
    assert b.names() == {"主", "备"}
    b.serve_keys()
    b.add_key("第三个")
    together(a, b, a.look(b.look(box)))
    assert a.names() == b.names() == {"主", "备", "第三个"}


def test_a_computer_that_comes_back_has_nothing_twice(pair: Pair) -> None:
    """The keys of the others never came here, so only the name says which account it is."""
    a, b = pair
    a.add("工作")
    for name in ("网关用", "备用"):
        a.add_key(name, base_url="https://api.example.com/v1")
    b.serve_keys()
    b.add_key("家里", api_key=OTHER_KEY)
    box = together(a, b, begin(a, b))
    everything = {"工作", "网关用", "备用", "家里"}
    assert b.names() == everything and len(b.rows()) == 4

    b.change("网关用", api_key="sk-another-one-of-this-name-0123456789")
    b.kept, b.number = Kept(book=new_book()), uuid.uuid4()  # it was taken out, and begins anew
    a.change("备用", note="inzwischen")
    together(a, b, b.look(a.look(box), first=True))
    # A key of its own under the same name is another account; the one without a key is not.
    for one in (a, b):
        assert sorted(row.name for row in one.rows()) == sorted([*everything, "网关用"])
    assert b.named("备用").note == "inzwischen"


# ---------------------------------------------------------------- deleting


def test_what_is_deleted_goes_everywhere(pair: Pair) -> None:
    a, b = pair
    full(a)
    box = together(a, b, begin(a, b))
    a.delete("个人")
    pool = next(p for p in a.call("GET", "/pools") if p["name"] == "接口")
    a.call("DELETE", f"/pools/{pool['id']}", status=204)
    box = together(a, b, b.look(a.look(box)))
    assert a.shown() == b.shown() and "个人" not in b.names() and set(b.shown()["pools"]) == {"日常"}
    a.change("工作", proxy_id=None)
    main, spare = (
        next(p["id"] for p in a.call("GET", "/proxies") if p["name"] == n) for n in ("新加坡", "东京")
    )
    for proxy in (main, spare):
        a.call("DELETE", f"/proxies/{proxy}", status=204)
    box = together(a, b, b.look(a.look(box)))
    assert b.shown()["proxies"] == {} and b.shown()["accounts"]["工作"][3] is None
    assert b"proxy-secret" not in box.dump() and "个人".encode() not in box.dump()


def test_one_that_is_signed_in_is_not_deleted_without_asking(pair: Pair) -> None:
    a, b = pair
    a.add("工作", note="wichtig")
    b.add("工作")
    box = together(a, b, begin(a, b))
    b.change("工作", tags=["neu"])  # does not know that it is deleted
    a.delete("工作")
    a_box = a.look(box)
    box = b.look(a_box)
    assert b.names() == {"工作"} and list(b.kept.held) == [b.record("工作")]
    assert list(box.living("account")) == []  # deleted wins over changed
    assert a.look(box) == box and a.names() == set()
    id = b.record("工作")
    box = b.decide(id, away=False)
    together(a, b, box)
    assert a.shown() == b.shown() and a.shown()["accounts"]["工作"][1:3] == (["neu"], "wichtig")
    a.delete("工作")
    box = b.look(a.look(b.kept.book))
    box = b.decide(b.record("工作"), away=True)
    together(a, b, box)
    assert a.names() == b.names() == set() and b.kept.held == {}


def test_a_key_that_is_only_here_is_not_deleted_without_asking(pair: Pair) -> None:
    a, b = pair
    a.add_key("OpenAI")
    b.add_key("OpenAI", OTHER_KEY)
    box = together(a, b, begin(a, b))
    assert len(a.names()) == 1 and len(b.rows()) == 2  # two keys are two accounts
    a.call("DELETE", f"/accounts/{next(r.id for r in a.rows() if r.secret_sealed)}", status=204)
    b.look(a.look(box))
    assert len(b.rows()) == 1


def test_a_login_that_was_removed(pair: Pair) -> None:
    a, b = pair
    one = a.add("工作")
    web = a.add("工作", provider=OTHER_TOOL, identity_id=one)
    box = together(a, b, begin(a, b))
    a.call("DELETE", f"/accounts/{web}/login", status=204)
    box = together(a, b, b.look(a.look(box)))
    assert [r.provider for r in b.rows()] == [TOOL]
    a.add("工作", provider=OTHER_TOOL, identity_id=one)
    together(a, b, b.look(a.look(box)))
    assert sorted(r.provider for r in b.rows()) == sorted([TOOL, OTHER_TOOL])
    assert len({r.identity_id for r in b.rows()}) == 1


@pytest.mark.parametrize(
    ("count", "of", "asks"), [(1, 2, False), (2, 6, False), (2, 5, True), (5, 20, False), (6, 20, True)]
)
def test_many_at_once_are_asked_about_on_the_other_computer(
    pair: Pair, count: int, of: int, asks: bool
) -> None:
    """They were deleted while the other one was away, one after the other."""
    a, b = pair
    names = [f"账号{n}" for n in range(of)]
    for name in names:
        a.add(name)
    box = together(a, b, begin(a, b))
    for name in names[:count]:
        a.delete(name)
        a.look()
    assert not a.kept.asking or of - count < 4
    if a.kept.asking:
        a.decide(*a.kept.asking, away=True)
    box = b.look(a.look(box))
    assert len(b.names()) == (of if asks else of - count) and len(b.kept.held) == (count if asks else 0)
    if asks:
        b.add("noch eins")  # everything else goes on
        box = a.look(b.look(box))
        assert "noch eins" in a.names()
        b.decide(*list(b.kept.held)[:1], away=True)
        box = b.decide(*b.kept.held, away=False)
        together(a, b, box)
        assert a.names() == b.names() and len(a.names()) == of
    else:
        together(a, b, box)


def test_many_at_once_are_not_sent_without_asking(pair: Pair) -> None:
    a, b = pair
    names = [f"账号{n}" for n in range(9)]
    for name in names:
        a.add(name, note=f"note {name}")
    a.add_pool("日常", *(r.id for r in a.rows()))
    box = together(a, b, begin(a, b))
    before = b.shown()
    a.delete(*names[:4])
    box = a.look(box)
    assert len(a.kept.asking) == 4 and len(list(box.living("account"))) == 9
    b.change(names[8], name="neu")
    a.look(b.look(box))
    assert len(a.names()) == 5 and "neu" in a.names() and len(b.names()) == 9
    b.change("neu", name=names[8])
    a.delete(names[4])  # one more joins those that wait
    a.look(b.look(a.kept.book))
    assert len(a.kept.asking) == 5
    box = a.decide(*a.kept.asking, away=False)
    together(a, b, box)
    shown = a.shown()
    assert shown["accounts"] == before["accounts"] == b.shown()["accounts"]
    assert sorted(shown["pools"]["日常"][3]) == sorted(before["pools"]["日常"][3])
    a.delete(*names[:4])
    a.look()
    together(a, b, a.decide(*a.kept.asking, away=True))
    assert len(b.names()) == (9 if b.kept.held else 5)


def test_a_list_that_is_suddenly_empty_empties_no_other(pair: Pair) -> None:
    a, b = pair
    full(a)
    box = together(a, b, begin(a, b))
    with a.session() as session:
        for row in session.scalars(select(accounts.Account)):
            session.delete(row)
    box = a.look(box)
    assert len(a.kept.asking) == 3
    b.look(box)
    assert len(b.names()) == 3
    a.decide(*a.kept.asking, away=False)
    assert a.names() == b.names()


# ---------------------------------------------------------------- a proxy is never quietly lost


def test_a_proxy_somebody_needs_comes_back(pair: Pair) -> None:
    a, b = pair
    a.add_proxy()
    box = together(a, b, begin(a, b))
    a.call("DELETE", f"/proxies/{a.call('GET', '/proxies')[0]['id']}", status=204)
    b.add("neu", proxy_id=uuid.UUID(b.call("GET", "/proxies")[0]["id"]))
    together(a, b, b.look(a.look(box)))
    assert a.shown() == b.shown() and a.shown()["accounts"]["neu"][3] == "新加坡"


def test_without_its_proxy_an_account_does_not_come_at_all(pair: Pair) -> None:
    """It would go out directly, and show where this computer is."""
    a, b = pair
    a.add("工作", proxy_id=uuid.UUID(a.add_proxy()))
    box = begin_only(a)
    [(id, record)] = list(box.living("proxy"))
    endpoint = record.get("endpoint")
    record.put("endpoint", {**endpoint, "port": 0}, later(box))
    b.look(box, first=True)
    assert b.names() == set() and list(b.kept.refused) == [id]
    record.put("endpoint", endpoint, later(box))
    b.look(box)
    assert b.shown()["accounts"]["工作"][3] == "新加坡"


def begin_only(a: Installation) -> Book:
    return a.look(first=True)


def test_an_account_kept_here_keeps_its_proxy(pair: Pair) -> None:
    a, b = pair
    proxy = a.add_proxy()
    a.add("工作", proxy_id=uuid.UUID(proxy))
    b.add("工作")
    box = together(a, b, begin(a, b))
    a.delete("工作")
    a.call("DELETE", f"/proxies/{proxy}", status=204)
    box = b.look(a.look(box))
    assert b.shown()["accounts"]["工作"][3] == "新加坡" and b.kept.held
    together(a, b, b.decide(*b.kept.held, away=False))
    assert a.shown() == b.shown() and a.shown()["accounts"]["工作"][3] == "新加坡"


# ---------------------------------------------------------------- what does not fit


def test_what_cannot_be_taken_over_is_no_change_of_ours(pair: Pair) -> None:
    a, b = pair
    a.add("工作")
    box = together(a, b, begin(a, b))
    id = a.record("工作")
    at = later(box)
    box.records[id].put("color", "no colour", at)
    box.records[id].put("name", "neu", at)
    box.records[id].put("something_new", 1, at)
    found = b.look(box)
    assert b.named("neu").color == a.named("工作").color
    assert found.records[id].get("color") == "no colour" and found.records[id].get("something_new") == 1
    assert b.kept.refused == {id: {"color": at}}
    b.change("neu", color="4")
    assert a.look(b.look(found)).records[id].get("color") == "4" and a.named("neu").color == "4"


def test_a_vendor_this_version_does_not_have(pair: Pair) -> None:
    a, b = pair
    a.add("工作")
    box = a.look(first=True)
    login = next(r for _, r in box.living("login"))
    login.put("provider", "from_the_future", later(box))
    found = b.look(box, first=True)
    assert b.names() == set() and len(list(found.living("account"))) == 1 and not b.kept.asking


def test_whoever_signs_in_with_another_account_here_changes_nothing_there(pair: Pair) -> None:
    a, b = pair
    a.add("工作", email="right@example.com", identity_key="right")
    box = together(a, b, begin(a, b))
    with b.session() as session:
        row = session.get_one(accounts.Account, b.named("工作").id)
        row.email, row.identity_key, row.status, row.status_reason = "wrong@example.com", "wrong", "ok", None
    together(a, b, a.look(b.look(box)))
    assert a.named("工作").email == "right@example.com" and b.named("工作").email == "wrong@example.com"


def test_an_account_that_becomes_a_seat_is_not_deleted_elsewhere(pair: Pair) -> None:
    a, b = pair
    a.add("工作")
    box = together(a, b, begin(a, b))
    with a.session() as session:
        plan = SeatPlan(workspace_id=a.ws, provider=TOOL, name="Team", places=1)
        session.add(plan)
        session.flush()
        session.add(
            Share(
                workspace_id=a.ws,
                kind="seat",
                seat_plan_id=plan.id,
                user_id=a.owner_id,
                account_id=a.named("工作").id,
            )
        )
    box = a.look(box)
    assert len(list(box.living("account"))) == 1 and b.look(box) and b.names() == {"工作"}


# ---------------------------------------------------------------- who is right when both changed it


def test_both_changed_it(pair: Pair) -> None:
    a, b = pair
    a.add("工作", note="alt")
    box = together(a, b, begin(a, b))
    a.change("工作", note="von A", color="2")
    a.look()
    b.change("工作", note="von B", name="B")
    box = together(a, b, a.look(b.look(a.look(box))))
    assert a.shown() == b.shown() and a.shown()["accounts"]["B"][0] == "2"
    record = box.records[a.record("B")]
    assert {record.get("note"), record.get("other:note")["v"]} == {"von A", "von B"}


def test_an_account_in_two_pools_is_in_one(pair: Pair) -> None:
    a, b = pair
    for name in ("eins", "zwei"):
        a.add(name)
    a.add_pool("P1")
    a.add_pool("P2")
    box = together(a, b, begin(a, b))

    def put(where: Installation, pool: str, *names: str) -> None:
        id = next(p["id"] for p in where.call("GET", "/pools") if p["name"] == pool)
        where.call(
            "PUT", f"/pools/{id}/members", json=[{"account_id": str(where.named(n).id)} for n in names]
        )

    put(a, "P1", "eins", "zwei")
    a.look()
    put(b, "P2", "zwei", "eins")
    together(a, b, a.look(b.look(a.look(box))))
    assert a.shown()["pools"] == b.shown()["pools"]
    assert sorted(len(p[3]) for p in a.shown()["pools"].values()) == [0, 2]


# ---------------------------------------------------------------- keys and one-time codes, switched on


def switch(where: Installation, on: bool) -> Book:
    with where.session() as session:
        round = where.round(session)
        round.put(VAULT, round.book.records[VAULT], "secrets", on)
        where.kept = round.end()
    where.look()
    return where.sent()


def _key(where: Installation, name: str) -> str:
    with where.session() as session:
        return accounts.secret(session, where.app.state.secret_box, where.named(name).id)


def test_keys_and_codes_go_along_once_they_are_switched_on(pair: Pair) -> None:
    a, b = pair
    a.add_key("OpenAI")
    a.add("工作")
    a.call("PUT", f"/accounts/{a.named('工作').id}/otp", json={"secret": OTP})
    box = together(a, b, begin(a, b))
    assert OTP.encode() not in box.dump()
    box = together(a, b, b.look(switch(a, True)))
    assert _key(b, "OpenAI") == GOOD_KEY and b.named("OpenAI").status == "unknown"
    assert b.call("GET", f"/accounts/{b.named('工作').id}")["has_otp"]
    b.serve_keys()
    b.change("OpenAI", api_key=OTHER_KEY)
    box = together(a, b, a.look(b.look(box)))
    assert _key(a, "OpenAI") == OTHER_KEY and GOOD_KEY.encode() not in box.dump()
    box = together(a, b, a.look(switch(b, False)))
    assert all(s.encode() not in box.dump() for s in (OTHER_KEY, GOOD_KEY, OTP))
    assert _key(a, "OpenAI") == _key(b, "OpenAI") == OTHER_KEY  # what they have they keep


def test_two_different_keys_when_it_is_switched_on(pair: Pair) -> None:
    a, b = pair
    a.add_key("OpenAI")
    box = together(a, b, begin(a, b))
    b.serve_keys()
    b.change("OpenAI", api_key=OTHER_KEY)
    box = together(a, b, a.look(b.look(box)))
    box = together(a, b, b.look(switch(a, True)))
    record = box.records[a.record("OpenAI")]
    login = next(r for _, r in box.living("login"))
    assert record and _key(a, "OpenAI") == _key(b, "OpenAI") == GOOD_KEY
    assert login.get("other:key")["v"]["api_key"] == OTHER_KEY


def test_a_key_written_by_one_that_has_not_heard_is_taken_out_again(pair: Pair) -> None:
    a, b = pair
    a.add_key("OpenAI")
    together(a, b, begin(a, b))
    box = together(a, b, b.look(switch(a, True)))
    a_box = switch(a, False)
    b.serve_keys()
    b.change("OpenAI", api_key=OTHER_KEY)
    assert OTHER_KEY.encode() in b.look(box).dump()
    box = together(a, b, a.look(b.look(a_box)))
    assert OTHER_KEY.encode() not in box.dump() and _key(a, "OpenAI") == GOOD_KEY


# ---------------------------------------------------------------- nothing of it is told


def test_nothing_of_the_list_is_in_the_log(pair: Pair, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    a, b = pair
    full(a)
    box = a.look(first=True)
    for _, record in box.living("account"):
        record.put("color", "hidden-colour", later(box))
    b.look(box, first=True)
    assert "not taken over" in caplog.text
    for word in ("proxy-secret-1", "hidden-colour", "月底续费", GOOD_KEY, "工作@example.com", "客户"):
        assert word not in caplog.text
    for kept in (a.kept, b.kept):
        assert not any(word in repr(kept) for word in ("proxy-secret-1", "hidden-colour", "月底续费"))


# ---------------------------------------------------------------- whatever people do


class Person:
    """Does something at random with the list of one computer."""

    def __init__(self, rnd: random.Random, where: Installation) -> None:
        self.rnd, self.where, self.count = rnd, where, 0

    def act(self) -> None:
        often = [self.add] * 2 + [self.change] * 3
        seldom = [self.go_through, self.pool, self.members, self.delete, self.delete_proxy, self.delete_pool]
        self.rnd.choice(often + seldom)()

    def _new(self, what: str) -> str:
        self.count += 1
        return f"{what}{self.where.number.hex[:3]}-{self.count}"

    def add(self) -> None:
        same = {"identity_key": f"i{self.rnd.randrange(4)}", "email": None} if self.rnd.random() < 0.4 else {}
        if same and any(r.identity_key == same["identity_key"] for r in self.where.rows()):
            return  # it is one already
        self.where.add(self._new("k"), provider=self.rnd.choice([TOOL, OTHER_TOOL]), **same)

    def _account(self) -> Any:
        rows = self.where.rows()
        return self.rnd.choice(rows) if rows else None

    def change(self) -> None:
        if (row := self._account()) is None:
            return
        value = self.rnd.choice(
            [
                {"color": str(self.rnd.randrange(1, 9))},
                {"note": self.rnd.choice(["", "x", "y"])},
                {"tags": self.rnd.sample(["a", "b", "c", "d"], self.rnd.randrange(4))},
                {"name": self._new("n")},
                {"timezone": self.rnd.choice([None, "device", "Asia/Tokyo"])},
            ]
        )
        self.where.call("PATCH", f"/accounts/{row.id}", json=value)

    def go_through(self) -> None:
        proxies = self.where.call("GET", "/proxies")
        if len(proxies) < 2 or self.rnd.random() < 0.3:
            host = f"{self.rnd.randrange(3)}.example.com"
            if all(p["host"] != host for p in proxies):
                self.where.add_proxy(self._new("p"), host=host)
            return
        if (row := self._account()) is not None:
            proxy = self.rnd.choice([*(p["id"] for p in proxies), None])
            self.where.call("PATCH", f"/accounts/{row.id}", json={"proxy_id": proxy})

    def pool(self) -> None:
        if len(self.where.call("GET", "/pools")) < 3:
            self.where.add_pool(self._new("g"))

    def _pool(self) -> Any:
        pools = self.where.call("GET", "/pools")
        return self.rnd.choice(pools) if pools else None

    def members(self) -> None:
        rows = [r for r in self.where.rows() if r.provider == TOOL]
        if (pool := self._pool()) is not None:
            chosen = self.rnd.sample(rows, self.rnd.randrange(len(rows) + 1))
            data = [{"account_id": str(r.id), "weight": self.rnd.randrange(1, 4)} for r in chosen]
            self.where.call("PUT", f"/pools/{pool['id']}/members", json=data)

    def delete(self) -> None:
        if (row := self._account()) is not None and self.rnd.random() < 0.5:
            self.where.call("DELETE", f"/accounts/{row.id}", status=204)

    def delete_proxy(self) -> None:
        unused = [p for p in self.where.call("GET", "/proxies") if not p["accounts"]]
        if unused:
            self.where.call("DELETE", f"/proxies/{self.rnd.choice(unused)['id']}", status=204)

    def delete_pool(self) -> None:
        if (pool := self._pool()) is not None and self.rnd.random() < 0.3:
            self.where.call("DELETE", f"/pools/{pool['id']}", status=204)

    def answer(self) -> None:
        for id in [*self.where.kept.held, *self.where.kept.asking]:
            self.where.decide(id, away=self.rnd.random() < 0.5)


@pytest.mark.parametrize("seed", range(20))
def test_both_end_up_with_the_same_whatever_people_do(pair: Pair, seed: int) -> None:
    rnd = random.Random(seed)
    people = [Person(rnd, where) for where in pair]
    for person in people:
        for _ in range(rnd.randrange(8)):
            person.act()
    box = begin(*pair)
    for _ in range(40):
        person = rnd.choice(people)
        if rnd.random() < 0.7:
            person.act()
        else:
            box = person.where.look(box)
        if rnd.random() < 0.1:
            person.where.look()
    a, b = pair
    for _ in range(12):
        box = b.look(a.look(box))
        same = a.look(box) == b.look(box) == box
        if same and not any((k.held, k.asking) != ({}, {}) for k in (a.kept, b.kept)):
            break
        for person in people:
            person.answer()
    else:
        pytest.fail("they never came to an end")
    assert a.shown() == b.shown()
    assert a.kept.refused == b.kept.refused == {}


def test_a_long_list(pair: Pair) -> None:
    a, b = pair
    with a.session() as session:
        for n in range(500):
            session.add(
                accounts.Account(
                    workspace_id=a.ws,
                    owner_id=a.owner_id,
                    provider=TOOL,
                    kind="tool",
                    login_method="browser",
                    name=f"账号 {n}",
                    status="ok",
                    identity_key=f"i{n}",
                    tags=["工作"],
                    options={},
                )
            )
    box = begin(a, b)
    a.change("账号 7", note="neu")
    box = b.look(a.look(box))
    assert len(box.dump()) < 1024 * 1024
    assert b.named("账号 7").note == "neu" and len(b.rows()) == 500


# ---------------------------------------------------------------- somebody works while the list is compared


@pytest.mark.parametrize("what", ["rename", "tag", "add", "delete"])
@pytest.mark.parametrize("news", [False, True])
def test_a_change_in_the_middle_of_a_look_is_not_lost(
    pair: Pair, what: str, news: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between reading the list and remembering how it was. The change would be remembered as if it had
    always been so, and never reach the other computer."""
    a, b = pair
    for name in ("eins", "zwei", "drei", "vier"):
        a.add(name)
    box = together(a, b, begin(a, b))
    if news:
        b.change("vier", note="von B")
        box = b.look(box)
    middle = threading.Event()
    take_over = taking.take_over

    def slowly(round: Any) -> None:
        middle.set()
        time.sleep(0.5)  # long enough for the person, if nothing keeps them out
        take_over(round)

    def person() -> None:
        assert middle.wait(10)
        row = a.named("eins")
        if what == "rename":
            a.call("PATCH", f"/accounts/{row.id}", json={"name": "umbenannt"})
        elif what == "tag":
            a.call("PATCH", f"/accounts/{row.id}", json={"tags": ["neu"]})
        elif what == "add":
            a.add("fuenf")
        else:
            a.call("DELETE", f"/accounts/{row.id}", status=204)

    monkeypatch.setattr(taking, "take_over", slowly)
    found = at_once(lambda: a.look(box), person)
    monkeypatch.setattr(taking, "take_over", take_over)
    assert not any(isinstance(f, BaseException) for f in found), found
    together(a, b, found[0])
    assert a.shown() == b.shown()
    accounts_now = b.shown()["accounts"]
    expected = {"rename": "umbenannt", "tag": "eins", "add": "fuenf"}.get(what)
    assert ("eins" not in accounts_now) if expected is None else expected in accounts_now
    assert what != "tag" or accounts_now["eins"][1] == ["neu"]
    assert not news or accounts_now["vier"][2] == "von B"
