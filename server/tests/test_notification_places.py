"""What pops up where: once, on the computer in use, never for what is settled or was there before."""

import threading
import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from thingprism.core.db import utcnow
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.models import User
from thingprism.modules.notifications import places, service
from thingprism.modules.notifications.models import Notification, NotificationPlace
from thingprism.modules.notifications.schemas import Category, PlaceIn, PulseIn
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role

from .conftest import add_member
from .fakes import note
from .hub import Hub

DESK, LAPTOP = uuid.uuid4(), uuid.uuid4()


class Person:
    """The owner, with ThingPrism open in one or more places."""

    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.since: str | None = None

    def look(self, place: uuid.UUID = DESK, idle: int = 0, **how: Any) -> dict[str, Any]:
        at = {"id": str(place), "kind": "desktop", "idle_seconds": idle, "in_front": False, "can_show": True}
        answer = self.hub.call("POST", "/notifications/pulse", json={"after": self.since, "place": at | how})
        self.since = self.since or answer["cursor"] or str(uuid.UUID(int=0))
        return answer

    def sees(self, place: uuid.UUID = DESK, idle: int = 0, **how: Any) -> list[str]:
        return [n["title"] for n in self.look(place, idle, **how)["pop_up"]]

    def is_told(self, title: str, category: Category = Category.PROXY_PROBLEM, **more: Any) -> int:
        with self.hub.session() as session:
            ids = list(session.scalars(select(User.id)))
            return service.notify(session, self.hub.ws, ids, category, title=note(title), **more)

    def chooses(self, **change: Any) -> None:
        self.hub.call("PUT", "/notifications/preferences", json=change)


@pytest.fixture
def person(hub: Hub) -> Person:
    return Person(hub)


def test_nothing_pops_up_for_what_was_there_before(person: Person) -> None:
    person.is_told("打开之前就有")
    assert person.sees() == []
    assert person.look()["unread"] == 1

    person.is_told("新的一条", detail=note("附上摘要"), level="success")
    [new] = person.look()["pop_up"]
    assert (new["title"], new["detail"], new["level"]) == ("新的一条", "附上摘要", "success")
    assert (new["banner"], new["sound"]) == (True, True)
    assert person.sees() == []  # said once, also to another tab


def test_it_pops_up_on_the_computer_in_use(person: Person) -> None:
    person.look(DESK, idle=3)
    person.look(LAPTOP, idle=7200)
    person.is_told("代理连不上")

    assert person.sees(LAPTOP, idle=7210) == []
    assert person.sees(DESK, idle=5) == ["代理连不上"]


def test_a_page_that_cannot_show_anything_does_not_keep_it_from_others(person: Person) -> None:
    person.look(DESK, idle=600)
    person.look(LAPTOP, idle=0, kind="browser", can_show=False)  # in the background, not allowed
    person.is_told("代理连不上")
    assert person.sees(LAPTOP, kind="browser", can_show=False) == []
    assert person.sees(DESK, idle=600) == ["代理连不上"]


def test_a_computer_that_was_closed_does_not_keep_it_either(person: Person) -> None:
    person.look(LAPTOP, idle=0)
    person.look(DESK, idle=60)
    with person.hub.session() as session:
        gone = utcnow() - timedelta(minutes=5)
        session.execute(
            update(NotificationPlace).where(NotificationPlace.place_id == LAPTOP).values(seen_at=gone)
        )
    person.is_told("代理连不上")
    assert person.sees(DESK, idle=60) == ["代理连不上"]


def test_everywhere_when_somebody_wants_that(person: Person) -> None:
    person.chooses(everywhere=True)
    person.look(DESK)
    person.look(LAPTOP, idle=7200)
    person.is_told("代理连不上")
    assert person.sees(LAPTOP, idle=7200) == person.sees(DESK) == ["代理连不上"]


def test_what_is_switched_off_stays_in_the_inbox(person: Person) -> None:
    person.look()
    person.is_told("换号了", Category.ACCOUNT_SWITCHED)
    person.is_told("快用完了", Category.QUOTA_LOW)
    assert person.sees() == ["快用完了"]

    person.chooses(categories=[{"key": "quota_low", "banner": False, "sound": True}])
    person.is_told("全用完了", Category.ALL_USED_UP)  # follows quota_low
    [only] = person.look()["pop_up"]
    assert (only["title"], only["banner"], only["sound"]) == ("全用完了", False, True)
    assert person.look()["unread"] == 3


def test_old_news_does_not_pop_up_when_a_computer_wakes(person: Person) -> None:
    person.look()
    person.is_told("半夜的事")
    with person.hub.session() as session:
        session.execute(update(Notification).values(created_at=utcnow() - timedelta(minutes=11)))
    answer = person.look()
    assert answer["pop_up"] == [] and answer["unread"] == 1


def test_a_window_they_are_looking_at(person: Person) -> None:
    person.look()
    person.is_told("等你批准", Category.WAITING, in_front=True)
    assert person.sees() == []
    person.chooses(quiet_in_front=False)
    person.is_told("还是等你", Category.WAITING, in_front=True)
    assert person.sees() == ["还是等你"]


def test_one_matter_is_told_once_until_it_is_settled(person: Person) -> None:
    person.look()
    matter = "proxy:1"
    assert person.is_told("代理连不上", matter=matter) == 1
    shown = person.look()["pop_up"][0]
    assert shown["matter"] == matter
    # Noticed again, after a restart for example; also when it has been read meanwhile.
    person.hub.call("POST", "/notifications/read", json={"all": True})
    assert person.is_told("代理连不上", matter=matter) == 0
    assert person.is_told("别的代理", matter="proxy:2") == 1

    with person.hub.session() as session:
        service.settle(session, person.hub.ws, matter)
        service.settle(session, person.hub.ws, "proxy:2")
    answer = person.look()
    assert answer["unread"] == 0 and answer["pop_up"] == []
    assert answer["settled"] == [shown["id"]]  # its system notification can go; the other never popped up
    assert person.is_told("代理又连不上", matter=matter) == 1
    assert person.sees() == ["代理又连不上"]


def test_somebody_new_hears_of_an_open_matter(person: Person) -> None:
    assert person.is_told("代理连不上", matter="proxy:1") == 1
    add_member(person.hub.app, person.hub.workspace_id, "new@example.com", "admin")
    assert person.is_told("代理连不上", matter="proxy:1") == 1


def test_only_one_of_many_who_ask_at_once(app: FastAPI, person: Person) -> None:
    person.look()
    person.is_told("代理连不上")
    data = PulseIn(
        after=uuid.UUID(person.since),
        place=PlaceIn(id=DESK, kind="desktop", idle_seconds=0, in_front=False, can_show=True),
    )
    found: list[int] = []
    start = threading.Barrier(4)

    def ask() -> None:
        with app.state.session_factory() as session:
            user_id = session.scalars(select(User.id)).one()
            user = identity.users_by_id(session, [user_id])[user_id]
            ctx = workspace.context(session, person.hub.ws, user, Role.OWNER)
            start.wait()
            shown = service.pulse(session, ctx, data).pop_up
            session.commit()
            found.append(len(shown))

    threads = [threading.Thread(target=ask) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(found) == [0, 0, 0, 1]


def test_who_is_away(person: Person) -> None:
    with person.hub.session() as session:
        owner = session.scalars(select(User.id)).one()
        assert places.last_active(session, [owner]) == {}
    person.look(LAPTOP, idle=30)
    person.look(DESK, idle=900)
    person.look(LAPTOP, idle=400)  # another tab of it, longer untouched
    with person.hub.session() as session:
        ago = utcnow() - places.last_active(session, [owner])[owner]
    assert timedelta(seconds=29) < ago < timedelta(seconds=60)
