"""The environment of an account: what was chosen, where it comes from, and moving it elsewhere."""

import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from alembic import command
from sqlalchemy import inspect, text

from thingprism.core import migrate
from thingprism.core.db import create_db_engine
from thingprism.core.errors import AppError
from thingprism.integrations.environment import Engine, EnvironmentSettings, applies, choose
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.environments import service as environments
from thingprism.modules.environments.models import AccountEnvironment
from thingprism.modules.proxies.models import Proxy

from .hub import Hub


def proxy(hub: Hub, **values: object) -> uuid.UUID:
    with hub.session() as session:
        row = Proxy(
            workspace_id=hub.ws,
            name="纽约",
            kind="http",
            host="proxy.test",
            port=8080,
            state="ok",
            exit_country="US",
            exit_timezone="America/New_York",
            exit_locale="en-US",
            **values,
        )
        session.add(row)
        session.flush()
        return row.id


# ---------------------------------------------------------------- time zone and language


@pytest.mark.parametrize(
    ("chosen", "expected"),
    [
        ({}, ("America/New_York", "en-US")),
        ({"timezone": "Asia/Tokyo"}, ("Asia/Tokyo", "en-US")),
        ({"timezone": "device", "locale": "device"}, (None, None)),
        ({"locale": "zh-CN"}, ("America/New_York", "zh-CN")),
    ],
)
def test_the_region_follows_the_exit_unless_chosen(
    hub: Hub, chosen: dict[str, str], expected: tuple[str | None, str | None]
) -> None:
    account = hub.account(proxy_id=proxy(hub))
    hub.call("PATCH", f"/accounts/{account}", json=chosen)
    with hub.session() as session:
        assert accounts.region(session, session.get_one(Account, account)) == expected


def test_without_a_proxy_the_region_is_the_computers(hub: Hub) -> None:
    account = hub.account()
    with hub.session() as session:
        assert accounts.region(session, session.get_one(Account, account)) == (None, None)


def test_a_changed_region_is_noted_and_an_unchanged_one_is_not(hub: Hub) -> None:
    account = hub.account()
    path = f"/accounts/{account}"
    assert hub.call("PATCH", path, json={"timezone": None, "note": "x"})["environment_note"] is None
    out = hub.call("PATCH", path, json={"timezone": "Asia/Tokyo"})
    assert out["timezone"] == "Asia/Tokyo" and out["environment_note"]["code"] == "env_region_changed"
    out = hub.call("PATCH", path, json={"proxy_id": str(proxy(hub)), "timezone": "Asia/Seoul"})
    assert out["environment_note"]["code"] == "env_proxy_changed", "the greater change is the one told"


def test_the_environment_goes_with_the_last_login(hub: Hub) -> None:
    first = hub.account()
    second = hub.account(provider="claude", identity_id=first)
    hub.call("PATCH", f"/accounts/{first}", json={"timezone": "Asia/Tokyo"})
    hub.call("DELETE", f"/accounts/{first}/login", status=204)
    with hub.session() as session:
        assert environments.settings_of(session, first).timezone == "Asia/Tokyo"
    hub.call("DELETE", f"/accounts/{second}", status=204)
    with hub.session() as session:
        assert session.get(AccountEnvironment, first) is None


# ---------------------------------------------------------------- to another computer


def test_settings_travel_without_ids_and_come_back_the_same(hub: Hub, workspace_id: str) -> None:
    from_, to = hub.account("a"), hub.account("b")
    with hub.session() as session:
        environments.change(
            session, hub.ws, from_, {"timezone": "Asia/Tokyo", "geolocation": "ask", "on_ip_change": "stop"}
        )
        data = environments.portable(session, hub.ws, from_)
        assert data["version"] == 1 and str(from_) not in str(data) and workspace_id not in str(data)
        assert environments.portable(session, uuid.uuid4(), from_)["timezone"] is None, "another workspace"
        environments.restore(session, _ctx(hub), to, data)
        assert environments.settings_of(session, to) == environments.settings_of(session, from_)
        noted = session.get_one(Account, to).environment_note
        assert noted is not None and noted.code == "env_region_changed"


def test_a_file_from_anywhere_is_checked(hub: Hub) -> None:
    account = hub.account()
    with hub.session() as session:
        environments.change(session, hub.ws, account, {"geolocation": "ask"})
        environments.restore(session, _ctx(hub), account, {"proxy_id": "x", "locale": "ja-JP", "version": 9})
        assert environments.settings_of(session, account) == EnvironmentSettings(locale="ja-JP")
        wrong = {
            "timezone": "Mars/Base",
            "locale": "ko-KR",
            "geolocation": "Paris",
            "window": {"width": 9**9},
        }
        environments.restore(session, _ctx(hub), account, wrong | {"block_local": {"no": "sense"}})
        assert environments.settings_of(session, account) == EnvironmentSettings(locale="ko-KR")
        with pytest.raises(AppError):
            environments.change(session, hub.ws, account, {"geolocation": "Paris"})


def test_nothing_is_known_before_a_check(hub: Hub) -> None:
    computer, account = hub.computer(), hub.account()
    with hub.session() as session:
        for identity in (account, None):
            assert set(environments.seen(session, hub.ws, computer.id, identity).values()) == {None}


def _ctx(hub: Hub) -> Any:
    return SimpleNamespace(workspace_id=hub.ws)


def test_the_migration_takes_the_region_along(tmp_path: Path) -> None:
    """One row per account, whatever the number of its logins; none for an account that chose nothing."""
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_db_engine(url)
    one, two, person, workspace = (uuid.uuid4().hex for _ in range(4))
    with engine.begin() as connection:
        config = migrate.alembic_config(url)
        config.attributes["connection"] = connection
        command.upgrade(config, "0031")
        connection.execute(text("PRAGMA defer_foreign_keys = ON"))
        columns = inspect(connection).get_columns("accounts")
        fill = {c["name"]: "0" for c in columns if not c["nullable"]} | {"tags": "[]", "options": "{}"}
        for number, (id_, identity, zone) in enumerate(
            [(one, person, "Asia/Tokyo"), (two, person, "Asia/Tokyo"), (uuid.uuid4().hex, workspace, None)]
        ):
            row = {**fill, "id": id_, "identity_id": identity, "workspace_id": workspace, "timezone": zone,
                   "provider": f"p{number}", "created_at": f"2026-12-0{number + 1} 00:00:00.000000",
                   "updated_at": "2026-12-01 00:00:00.000000"}  # fmt: skip
            names = ", ".join(row)
            places = ", ".join(f":{name}" for name in row)
            connection.execute(text(f"INSERT INTO accounts ({names}) VALUES ({places})"), row)  # noqa: S608
        command.upgrade(config, "0032")
        found = connection.execute(
            text("SELECT identity_id, timezone, geolocation FROM account_environments")
        )
        assert [tuple(r) for r in found] == [(person, "Asia/Tokyo", "deny")]
        assert "timezone" not in {c["name"] for c in inspect(connection).get_columns("accounts")}
        connection.rollback()  # the workspace of these rows does not exist


# ---------------------------------------------------------------- engines


def test_only_what_was_tried_is_claimed() -> None:
    assert applies("browser", "macos").timezone and applies("browser", "macos").locale
    assert not applies("browser", "windows").timezone
    assert not applies("browser", "macos").signed_in, "a browser does not say who is signed in"
    embedded = applies("embedded", "macos")
    assert embedded.signed_in and embedded.webrtc and not (embedded.timezone or embedded.locale)
    assert not applies("embedded", "windows").webrtc and not applies("embedded", "linux").webrtc, (
        "not measured"
    )


def test_the_engine_that_can_do_what_the_account_needs() -> None:
    both: frozenset[Engine] = frozenset({"embedded", "browser"})
    assert choose("auto", "macos", both, needs=["timezone"]) == "browser"
    assert choose("auto", "macos", both) == "embedded"
    assert choose("embedded", "macos", both, needs=["locale"]) == "embedded", "the user's word counts"
    assert choose("embedded", "macos", frozenset({"browser"})) is None
    assert choose("auto", "linux", frozenset()) is None
