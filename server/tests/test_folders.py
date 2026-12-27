"""A folder remembers its account (modules/folders): one answer per computer, folder and tool, given only
to somebody who could open that window now."""

import uuid
from typing import Any

import pytest

from thingprism.core.errors import Forbidden
from thingprism.modules.folders import paths, service
from thingprism.modules.workspace import service as workspace

from .conftest import add_member, login_as
from .hub import OTHER_TOOL, TOOL, Computer, Hub

SHOP = "/Users/me/code/shop"


def ask(hub: Hub, computer: Computer, path: str = SHOP, provider: str = TOOL) -> dict[str, Any] | None:
    where = {"device_id": str(computer.id), "path": path, "provider": provider}
    return hub.call("GET", "/instances/defaults", params=where)


def remember(hub: Hub, computer: Computer, path: str = SHOP, provider: str = TOOL, **target: Any) -> None:
    owner = uuid.UUID(hub.call("GET", "/members")[0]["user_id"])
    with hub.session() as session:
        ctx = workspace.member_context(session, hub.ws, owner)
        assert ctx is not None
        service.remember(session, ctx, computer.id, path, provider, **target)


def account(account_id: uuid.UUID) -> dict[str, Any]:
    return {"account_id": str(account_id), "pool_id": None}


def test_the_last_choice_counts_and_can_be_forgotten(hub: Hub) -> None:
    computer = hub.computer()
    first, second = hub.account("甲", computer=computer), hub.account("乙", computer=computer)
    assert ask(hub, computer) is None

    remember(hub, computer, account_id=first)
    remember(hub, computer, account_id=second)

    assert ask(hub, computer) == account(second)
    assert ask(hub, computer, SHOP + "/") == ask(hub, computer, "/Users/me/./code//shop") == account(second)
    assert ask(hub, computer, "/Users/me/code/blog") is None, "another folder"
    assert ask(hub, computer, provider=OTHER_TOOL) is None, "another tool"
    assert ask(hub, hub.computer("另一台", embedded=False)) is None, "another computer"
    where = {"device_id": str(computer.id), "path": SHOP, "provider": TOOL}
    for _ in range(2):
        hub.call("DELETE", "/instances/defaults", status=204, params=where)
    assert ask(hub, computer) is None


def test_a_pool_can_be_remembered_in_place_of_an_account(hub: Hub) -> None:
    computer = hub.computer()
    member = hub.account("甲", computer=computer)
    remember(hub, computer, account_id=member)
    pool = {"name": "主力池", "provider": TOOL, "account_ids": [str(member)]}
    pool_id = hub.call("POST", "/pools", status=201, json=pool)["id"]
    remember(hub, computer, pool_id=uuid.UUID(pool_id))
    assert ask(hub, computer) == {"account_id": None, "pool_id": pool_id}
    hub.call("DELETE", f"/pools/{pool_id}", status=204)
    assert ask(hub, computer) is None
    with pytest.raises(ValueError, match="one account or one pool"):
        remember(hub, computer)


def test_an_account_that_cannot_be_used_is_not_suggested(hub: Hub) -> None:
    computer, other = hub.computer(), hub.computer("另一台", embedded=False)
    chosen = hub.account("甲", computer=computer)
    remember(hub, computer, account_id=chosen)
    hub.call("PATCH", f"/accounts/{chosen}", json={"paused": True})
    assert ask(hub, computer) is None
    hub.call("PATCH", f"/accounts/{chosen}", json={"paused": False})
    assert ask(hub, computer) == account(chosen), "it is remembered all the while"
    hub.quota(chosen, 0, 50)
    assert ask(hub, computer) is None
    hub.quota(chosen, 90, 90)
    hub.with_session(lambda s: setattr(service.accounts.get(s, hub.ws, chosen), "device_id", other.id))
    assert ask(hub, computer) is None, "it is signed in somewhere else now"
    hub.with_session(lambda s: setattr(service.accounts.get(s, hub.ws, chosen), "device_id", computer.id))
    hub.call("DELETE", f"/accounts/{chosen}", status=204)
    assert ask(hub, computer) is None


def test_nobody_learns_what_others_do_on_their_computers(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "colleague@example.com", "member")
    people = {m["email"]: uuid.UUID(m["user_id"]) for m in hub.call("GET", "/members")}
    laptop = hub.computer("同事的电脑", owner_id=people["colleague@example.com"], embedded=False)
    where = {"device_id": str(laptop.id), "path": SHOP, "provider": TOOL}
    assert hub.refused("GET", "/instances/defaults", params=where)["code"] == "device_private"
    assert hub.refused("DELETE", "/instances/defaults", params=where)["code"] == "device_private"
    with pytest.raises(Forbidden):
        remember(hub, laptop, account_id=hub.account())
    login_as(hub.client, "colleague@example.com")
    assert ask(hub, laptop) is None
    where["device_id"] = str(uuid.uuid4())
    assert hub.refused("GET", "/instances/defaults", params=where)["code"] == "device_gone"


def test_a_folder_needs_its_whole_path(hub: Hub) -> None:
    computer = hub.computer()
    where = {"device_id": str(computer.id), "path": "code/shop", "provider": TOOL}
    assert hub.refused("GET", "/instances/defaults", params=where)["code"] == "folder_not_absolute"


@pytest.mark.parametrize(
    ("windows", "one", "other", "same"),
    [
        (False, "/a/b", "/a/b/", True),
        (False, "//a/b", "/a/c/../b", True),
        (False, "~/code", "~/code/", True),
        (False, "/a/b", "/a/B", False),
        (True, r"C:\Code\Shop", "c:/code/shop/", True),
        (True, r"C:\code", r"D:\code", False),
        (True, r"\\server\share\x", r"\\SERVER\share\x\.", True),
    ],
)
def test_spellings_of_one_folder(windows: bool, one: str, other: str, same: bool) -> None:
    cleaned = [paths.clean(p, windows=windows) or "" for p in (one, other)]
    assert all(cleaned)
    keys = [paths.key(p, windows=windows) for p in cleaned]
    assert (keys[0] == keys[1]) is same


@pytest.mark.parametrize(
    ("windows", "path"),
    [(False, "a/b"), (False, "  "), (False, r"C:\a"), (True, "a"), (True, r"\a"), (True, "/a"), (True, "")],
)
def test_what_is_no_whole_path(windows: bool, path: str) -> None:
    assert paths.clean(path, windows=windows) is None


def test_a_computer_reports_where_a_window_was_opened(hub: Hub) -> None:
    computer = hub.computer()
    first = hub.account("甲", computer=computer)
    with hub.session() as session:
        service.remember_opened(session, computer.id, SHOP + "/", TOOL, account_id=first)
        service.remember_opened(session, computer.id, "code/shop", TOOL, account_id=first)  # only noted
        service.remember_opened(session, uuid.uuid4(), SHOP, TOOL, account_id=first)  # gone meanwhile
    assert ask(hub, computer) == account(first)
