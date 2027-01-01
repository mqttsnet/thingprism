"""Two installations of the same person, each with its own database, as on two computers."""

import contextlib
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from thingprism.app import create_app
from thingprism.core.config import Settings
from thingprism.integrations.proxies import ProxyError
from thingprism.integrations.proxies.device import CheckResult
from thingprism.integrations.sync.book import Book, Record
from thingprism.integrations.web import Outbound
from thingprism.models import Base
from thingprism.modules.accounts import service as accounts
from thingprism.modules.identity.models import User
from thingprism.modules.sync import bringing
from thingprism.modules.sync.kept import SECRETS, Kept, Round
from thingprism.modules.workspace import service as workspace

from .conftest import OWNER, SECRET_KEY, SETUP_TOKEN, use_csrf
from .hub import GOOD_KEY, KEY_PROVIDER, TOOL, Hub

VAULT = uuid.UUID(int=0x5E77, version=4)


def one_more_app(place: Path, database_url: str | None = None) -> FastAPI:
    """Another computer, or a server. (What modules keep for the whole process is set again to the same.)"""
    return create_app(
        Settings(
            data_dir=place,
            database_url=database_url or f"sqlite:///{place / 'own.db'}",
            setup_token=SETUP_TOKEN,
            secret_key=SecretStr(SECRET_KEY),
            embedded_runner=False,
            runner_dir=place / "runner",
        )
    )


@contextlib.contextmanager
def set_up(app: FastAPI) -> Iterator[tuple[TestClient, str]]:
    """Somebody has it, for one test. Nothing reaches the network."""

    def down(*_a: Any, **_k: Any) -> CheckResult:
        return CheckResult(None, ProxyError("proxy_unreachable", "连不上"), {}, None)

    def refuse(*_a: Any, **_k: Any) -> None:
        raise AssertionError("this test tried to go out to the network")

    app.state.proxy_monitor.probe = down
    app.state.outbound = Outbound(transport=httpx2.MockTransport(refuse))  # type: ignore[arg-type]
    try:
        with TestClient(app) as client:
            assert client.post("/api/setup", json={**OWNER, "setup_token": SETUP_TOKEN}).status_code == 200
            use_csrf(client)
            yield client, client.get("/api/workspaces").json()[0]["id"]
    finally:
        app.state.log_keeper.flush()
        with app.state.engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(table.delete())
        app.state.setup_token = SETUP_TOKEN


def new_book(*, secrets: bool = False) -> Book:
    book = Book(salt="0123456789abcdef0123")
    book.records[VAULT] = Record(kind="settings", by=VAULT)
    book.records[VAULT].put(SECRETS, secrets, "0" * 24)
    return book


@dataclass
class Installation(Hub):
    """With what it remembers of the list the two share. Boxes are handed over as they are: how they are
    locked and carried is tested elsewhere."""

    number: uuid.UUID = field(default_factory=uuid.uuid4)
    kept: Kept = field(default_factory=lambda: Kept(book=new_book()))
    new_proxies: list[uuid.UUID] = field(default_factory=list)

    def look(self, box: Book | None = None, *, first: bool = False) -> Book:
        """Fetch ``box``, bring it in, and give back what this computer writes. Without a box it is away: it
        only notes what was changed."""
        with self.session() as session:
            round = self.round(session)
            bringing.bring_in(round, None if box is None else Book.load(box.dump()), first=first)
            self.kept = Kept.model_validate_json(round.end().model_dump_json())
            self.new_proxies += round.new_proxies
        return self.sent() if box is not None or first else self.kept.book

    def sent(self) -> Book:
        self.kept.unsent.clear()
        return Book.load(self.kept.book.checked())

    def round(self, session: Any) -> Round:
        ctx = workspace.member_context(session, self.ws, self.owner_id)
        assert ctx is not None
        return Round.begin(session, ctx, self.app.state.secret_box, self.number, self.kept)

    def decide(self, *ids: uuid.UUID, away: bool) -> Book:
        with self.session() as session:
            round = self.round(session)
            bringing.decide(round, ids, away=away)
            self.kept = round.end()
        self.look()
        return self.sent()

    @property
    def owner_id(self) -> uuid.UUID:
        with self.app.state.session_factory() as session:
            return session.scalars(select(User.id)).one()

    # ------------------------------------------------------------ somebody works with it

    def add(
        self,
        name: str,
        *,
        provider: str = TOOL,
        tags: Sequence[str] = (),
        signed_in: bool = True,
        **values: Any,
    ) -> uuid.UUID:
        """An account of the person whose computer it is."""
        values.setdefault("identity_key", f"id-{name}")
        values.setdefault("email", f"{name}@example.com")
        row = self.account(name, provider=provider, owner_id=self.owner_id, **values)
        with self.session() as session:
            made = session.get_one(accounts.Account, row)
            made.tags, made.status = list(tags), "ok" if signed_in else "needs_login"
        return row

    def add_key(self, name: str, key: str = GOOD_KEY, **more: Any) -> uuid.UUID:
        self.serve_keys()
        data = {"provider": KEY_PROVIDER, "name": name, "api_key": key, **more}
        return uuid.UUID(self.call("POST", "/accounts", status=201, json=data)["id"])

    def add_proxy(self, name: str | None = "新加坡", **more: Any) -> str:
        data = {"name": name, "kind": "socks5", "host": "sg.example.com", "port": 1080, "username": "me"}
        out = self.call("POST", "/proxies", status=201, json={**data, "password": "proxy-secret-1", **more})
        return out["id"]

    def add_pool(self, name: str, *members: uuid.UUID, **more: Any) -> str:
        data = {"name": name, "use": "launch", "provider": TOOL, "account_ids": [str(m) for m in members]}
        return self.call("POST", "/pools", status=201, json={**data, **more})["id"]

    def change(self, name: str, /, **values: Any) -> None:
        self.call("PATCH", f"/accounts/{self.named(name).id}", json=values)

    def delete(self, *names: str) -> None:
        for name in names:
            self.call("DELETE", f"/accounts/{self.named(name).id}", status=204)

    # ------------------------------------------------------------ what is in the list

    def shown(self) -> dict[str, Any]:
        """The list as its pages show it, without what belongs to this computer alone."""
        proxies = {p["id"]: p for p in self.call("GET", "/proxies")}
        found = self.call("GET", "/accounts")
        names = {login["account_id"]: a["name"] for a in found for login in a["logins"]}
        return {
            "accounts": {
                a["name"]: (
                    a["color"],
                    sorted(a["tags"]),
                    a["note"],
                    proxies[a["proxy_id"]]["name"] if a["proxy_id"] else None,
                    sorted((login["provider"], login["email"]) for login in a["logins"]),
                )
                for a in found
            },
            "proxies": {
                p["name"]: (p["host"], p["port"], p["username"], p["on_down"]) for p in proxies.values()
            },
            "pools": {
                p["name"]: (
                    p["use"],
                    p["strategy"],
                    p["limit_week"],
                    [names[m["account_id"]] for m in p["members"]],
                )
                for p in self.call("GET", "/pools")
            },
        }

    def rows(self) -> list[accounts.Account]:
        with self.app.state.session_factory() as session:
            return list(session.scalars(select(accounts.Account).order_by(accounts.Account.created_at)))

    def named(self, name: str) -> accounts.Account:
        return next(row for row in self.rows() if row.name == name)

    def names(self) -> set[str]:
        return {row.name for row in self.rows()}

    def record(self, name: str) -> uuid.UUID:
        """The record of an account in the book."""
        local = self.named(name).identity_id
        records = self.kept.book.records
        return next(
            i for i, other in self.kept.here.items() if other == local and records[i].kind == "account"
        )
