"""Gateway request origin tracking, account expiry notifications, and transfer scheduling restore."""

import base64
import csv
import io
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.integrations import bundle
from thingprism.integrations.bundle import Cost
from thingprism.modules.accounts import expiring
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.gateway.models import GatewayRequest
from thingprism.modules.gateway.origin import HIDDEN, classify_origin
from thingprism.modules.notifications.models import Notification

from .conftest import OWNER
from .hub import Hub

PASSWORD = "correct horse"


@pytest.fixture
def fast_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bundle, "Cost", lambda *a: Cost(*a) if a else Cost(1024, 1, 1))


def test_classify_origin_covers_local_lan_remote_and_mapped_ipv6() -> None:
    assert classify_origin(None) == (None, None)
    assert classify_origin("") == (None, None)
    assert classify_origin("testclient") == (None, "local")
    assert classify_origin(HIDDEN) == (None, "remote")
    assert classify_origin("127.0.0.1") == ("127.0.0.1", "local")
    assert classify_origin("::1") == ("::1", "local")
    assert classify_origin("::ffff:127.0.0.1") == ("127.0.0.1", "local")
    assert classify_origin("192.168.1.42") == ("192.168.1.42", "lan")
    assert classify_origin("::ffff:192.168.1.42") == ("192.168.1.42", "lan")
    assert classify_origin("10.0.0.8") == ("10.0.0.8", "lan")
    assert classify_origin("203.0.113.9") == ("203.0.113.9", "remote")


def test_gateway_request_origin_filter_and_csv_export(hub: Hub) -> None:
    app_out = hub.call("POST", "/gateway/apps", status=201, json={"name": "LAN App"})
    app_id = uuid.UUID(app_out["id"])
    now = utcnow()
    with hub.session() as session:
        session.add_all(
            [
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="LAN App",
                    at=now - timedelta(seconds=3),
                    protocol="chat",
                    model="gpt-5-mini",
                    route=[{"provider": "openai", "account_id": None, "code": None}],
                    status=200,
                    client_ip="127.0.0.1",
                    client_scope="local",
                ),
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="LAN App",
                    at=now - timedelta(seconds=2),
                    protocol="chat",
                    model="gpt-5-mini",
                    route=[{"provider": "openai", "account_id": None, "code": None}],
                    status=200,
                    client_ip="192.168.1.88",
                    client_scope="lan",
                ),
                GatewayRequest(
                    workspace_id=hub.ws,
                    app_id=app_id,
                    app_name="LAN App",
                    at=now - timedelta(seconds=1),
                    protocol="chat",
                    model="gpt-5-mini",
                    route=[{"provider": "openai", "account_id": None, "code": None}],
                    status=200,
                    client_ip="203.0.113.9",
                    client_scope="remote",
                ),
            ]
        )

    all_rows = hub.call("GET", "/gateway/requests")
    assert len(all_rows) == 3
    assert [r["client_scope"] for r in all_rows] == ["remote", "lan", "local"]
    assert all_rows[1]["client_ip"] == "192.168.1.88"

    lan_rows = hub.call("GET", "/gateway/requests?origin=lan")
    assert len(lan_rows) == 1
    assert lan_rows[0]["client_ip"] == "192.168.1.88"

    csv_resp = hub.call("GET", "/gateway/requests/export?origin=lan")
    parsed = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(parsed) == 1
    assert parsed[0]["client_scope"] == "lan"
    assert parsed[0]["client_ip"] == "192.168.1.88"


def test_account_expiry_notifications_dedupe_escalate_and_settle(hub: Hub) -> None:
    account_id = hub.account("Expiring Key", provider="openai")
    now = utcnow()
    soon = (now + timedelta(days=5)).date()
    past = (now - timedelta(days=1)).date()
    renewed = (now + timedelta(days=30)).date()

    hub.call("PATCH", f"/accounts/{account_id}", json={"expires_on": soon.isoformat()})
    with hub.session() as session:
        expiring.tell(session, now)
        expiring.tell(session, now)  # idempotent: must not duplicate
        open_notes = list(
            session.scalars(
                select(Notification).where(
                    Notification.workspace_id == hub.ws,
                    Notification.ref_id == account_id,
                    Notification.settled_at.is_(None),
                )
            )
        )
        assert len(open_notes) == 1
        assert open_notes[0].matter == expiring.soon_matter(account_id)
        assert open_notes[0].title_reason is not None
        assert open_notes[0].title_reason.code == "note_account_expires"
        assert open_notes[0].level == "warning"

    # Once past expiry, upcoming warning settles and expired error notification opens.
    hub.call("PATCH", f"/accounts/{account_id}", json={"expires_on": past.isoformat()})
    with hub.session() as session:
        open_notes = list(
            session.scalars(
                select(Notification).where(
                    Notification.workspace_id == hub.ws,
                    Notification.ref_id == account_id,
                    Notification.settled_at.is_(None),
                )
            )
        )
        assert len(open_notes) == 1
        assert open_notes[0].matter == expiring.expired_matter(account_id)
        assert open_notes[0].title_reason is not None
        assert open_notes[0].title_reason.code == "note_account_expired"
        assert open_notes[0].level == "error"

    # Renewing beyond 7 days immediately settles open expiry alerts.
    hub.call("PATCH", f"/accounts/{account_id}", json={"expires_on": renewed.isoformat()})
    with hub.session() as session:
        open_notes = list(
            session.scalars(
                select(Notification).where(
                    Notification.workspace_id == hub.ws,
                    Notification.ref_id == account_id,
                    Notification.settled_at.is_(None),
                )
            )
        )
        assert open_notes == []


def test_transfer_preserves_member_weight_and_concurrency(hub: Hub, fast_bundle: None) -> None:
    account_id = hub.account("Weighted Key", provider="openai")
    with hub.session() as session:
        row = accounts.get(session, hub.ws, account_id)
        accounts.keep_key(hub.app.state.secret_box, row, "sk-canary-transfer-weight-1")
    pool = hub.call("POST", "/pools", status=201, json={"name": "Weighted Pool", "use": "gateway"})
    hub.call(
        "PUT",
        f"/pools/{pool['id']}/members",
        json=[
            {
                "account_id": str(account_id),
                "backup": False,
                "paused": False,
                "weight": 4,
                "max_concurrency": 6,
            }
        ],
    )
    exported = hub.call(
        "POST",
        "/transfer/export",
        json={"ids": [str(account_id)], "password": PASSWORD, "my_password": OWNER["password"]},
    )
    file_b64 = base64.b64encode(exported.content).decode()

    # Clear workspace and import back.
    with hub.session() as session:
        for row in session.query(Account):
            session.delete(row)
    for existing_pool in hub.call("GET", "/pools"):
        hub.call("DELETE", f"/pools/{existing_pool['id']}", status=204)

    preview = hub.call("POST", "/transfer/preview", json={"file": file_b64, "password": PASSWORD})
    key = preview["accounts"][0]["key"]
    hub.call(
        "POST",
        "/transfer/import",
        json={
            "file": file_b64,
            "password": PASSWORD,
            "accounts": [{"key": key, "if_here": "skip"}],
            "proxy": "own",
        },
    )
    pools_after = hub.call("GET", "/pools")
    assert len(pools_after) == 1
    member = pools_after[0]["members"][0]
    assert member["weight"] == 4
    assert member["max_concurrency"] == 6
