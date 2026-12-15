"""Phones: pairing codes, paired phones as login devices, 允许手机连接 and the phone app at /m/."""

import socket
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.app import create_app
from thingprism.core import lan
from thingprism.core.config import Settings
from thingprism.core.db import utcnow
from thingprism.modules.identity import service as identity
from thingprism.modules.phone import service as phone
from thingprism.modules.phone.models import PairingCode, PhoneSettings
from thingprism.modules.phone.schemas import PhoneAccessIn

from .conftest import add_member, login_as, use_csrf

MEMBER = "member@example.com"


def security_events(client: TestClient, action: str) -> list[dict]:
    response = client.get("/api/admin/security-events", params={"limit": 100})
    assert response.status_code == 200, response.text
    return [e for e in response.json()["items"] if e["action"] == action]


def new_code(client: TestClient) -> str:
    response = client.post("/api/auth/pairing-codes")
    assert response.status_code == 201, response.text
    return response.json()["code"]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def health(port: int) -> int:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as response:
        return response.status


@pytest.fixture
def listener(app: FastAPI) -> Iterator[lan.PhoneListener]:
    yield app.state.phone_listener
    app.state.phone_listener.stop()


@pytest.fixture
def deployment(app: FastAPI) -> Iterator[Callable[..., None]]:
    """Pretend to be another kind of install: ``deployment("docker", public_url=...)``."""
    original: Settings = app.state.settings

    def use(kind: str, **changes: object) -> None:
        app.state.settings = original.model_copy(update={"deployment": kind, **changes})

    yield use
    app.state.settings = original


# ---------------------------------------------------------------- pairing codes


def test_a_pairing_code_signs_a_phone_in_once(client: TestClient, app: FastAPI, owner: dict) -> None:
    response = client.post("/api/auth/pairing-codes")
    assert response.status_code == 201
    created = response.json()
    code = created["code"]
    assert len(code) >= 20

    phone_client = TestClient(app)
    paired = phone_client.post("/api/auth/pair", json={"code": code})
    assert paired.status_code == 200, paired.text
    assert paired.json()["email"] == owner["email"]
    assert "tp_session" in phone_client.cookies and "tp_csrf" in phone_client.cookies
    assert phone_client.get("/api/auth/me").json()["id"] == owner["id"]

    again = TestClient(app).post("/api/auth/pair", json={"code": code})
    assert again.status_code == 401
    assert again.json()["error"]["code"] == "pairing_code_invalid"

    # Only the digest is kept.
    with app.state.session_factory() as session:
        rows = session.scalars(select(PairingCode)).all()
    assert len(rows) == 1
    assert rows[0].code_digest != code and code not in rows[0].code_digest
    assert rows[0].used_at is not None


def test_paired_phones_are_login_devices_that_can_be_signed_out(
    client: TestClient, app: FastAPI, owner: dict
) -> None:
    phone_client = TestClient(app, headers={"user-agent": "Mozilla/5.0 (iPhone) ThingPrismApp"})
    assert phone_client.post("/api/auth/pair", json={"code": new_code(client)}).status_code == 200
    second = TestClient(app)
    assert second.post("/api/auth/pair", json={"code": new_code(client)}).status_code == 200

    sessions = client.get("/api/auth/sessions").json()
    paired = [s for s in sessions if s["method"] == "pairing"]
    assert len(paired) == 2
    assert any("ThingPrismApp" in s["user_agent"] for s in paired)
    assert not any(s["mfa"] for s in paired)

    target = next(s for s in paired if "ThingPrismApp" in s["user_agent"])
    assert client.delete(f"/api/auth/sessions/{target['id']}").status_code == 204
    assert phone_client.get("/api/auth/me").status_code == 401
    assert second.get("/api/auth/me").status_code == 200

    revoked = security_events(client, "auth.session_revoked")
    assert revoked[0]["details"]["method"] == "pairing"
    logins = [e for e in security_events(client, "auth.login") if e["details"]["method"] == "pairing"]
    assert len(logins) == 2
    created = security_events(client, "auth.pairing_code_created")
    assert len(created) == 2 and created[0]["user_id"] == owner["id"]


def test_codes_expire_and_a_new_code_ends_the_old_one(client: TestClient, app: FastAPI, owner: dict) -> None:
    first = new_code(client)
    second = new_code(client)
    stale = TestClient(app).post("/api/auth/pair", json={"code": first})
    assert stale.status_code == 401

    with app.state.session_factory.begin() as session:
        session.execute(update(PairingCode).values(expires_at=utcnow() - timedelta(seconds=1)))
    expired = TestClient(app).post("/api/auth/pair", json={"code": second})
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "pairing_code_invalid"

    reasons = [e["details"]["reason"] for e in security_events(client, "auth.pairing_failed")]
    assert sorted(reasons) == ["expired", "expired"]
    assert all(e["failed"] for e in security_events(client, "auth.pairing_failed"))


def test_a_disabled_member_cannot_pair(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "editor")
    member = TestClient(app)
    login_as(member, MEMBER)
    code = new_code(member)
    member_id = member.get("/api/auth/me").json()["id"]
    assert client.patch(f"/api/admin/users/{member_id}", json={"status": "disabled"}).status_code == 200

    refused = TestClient(app).post("/api/auth/pair", json={"code": code})
    assert refused.status_code == 401
    assert security_events(client, "auth.pairing_failed")[0]["details"]["reason"] == "disabled"


def test_making_codes_is_limited_per_member(client: TestClient, owner: dict) -> None:
    for _ in range(phone.CODES_PER_USER):
        new_code(client)
    limited = client.post("/api/auth/pairing-codes")
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "pairing_code_limit"
    assert 3500 < limited.json()["error"]["details"]["retry_after"] <= 3600


def test_wrong_codes_lock_the_address(client: TestClient, app: FastAPI, owner: dict) -> None:
    good = new_code(client)
    stranger = TestClient(app)
    for _ in range(phone.PAIR_FAILURES_PER_IP):
        assert stranger.post("/api/auth/pair", json={"code": "guess"}).status_code == 401

    locked = stranger.post("/api/auth/pair", json={"code": good})
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "pairing_locked"
    assert "tp_session" not in stranger.cookies


def test_pairing_ends_the_session_the_phone_had(client: TestClient, app: FastAPI, workspace_id: str) -> None:
    add_member(app, workspace_id, MEMBER, "editor")
    phone_client = TestClient(app)
    login_as(phone_client, MEMBER)
    before = phone_client.cookies.get("tp_session")

    assert phone_client.post("/api/auth/pair", json={"code": new_code(client)}).status_code == 200
    assert phone_client.cookies.get("tp_session") != before
    member = TestClient(app, cookies={"tp_session": before or ""})
    assert member.get("/api/auth/me").status_code == 401


def test_pairing_needs_a_signed_in_member(app: FastAPI, owner: dict) -> None:
    assert TestClient(app).post("/api/auth/pairing-codes").status_code == 401
    assert TestClient(app).get("/api/auth/phone").status_code == 401


# ---------------------------------------------------------------- 允许手机连接


def test_phone_access_opens_and_closes_a_port(
    client: TestClient, owner: dict, listener: lan.PhoneListener
) -> None:
    info = client.get("/api/auth/phone").json()
    assert info["deployment"] == "source"
    assert info["manage"] is True
    assert info["access"] == {
        "available": True,
        "enabled": False,
        "port": 8736,
        "running": False,
        "error": None,
    }

    port = free_port()
    opened = client.put("/api/admin/phone-access", json={"enabled": True, "port": port})
    assert opened.status_code == 200, opened.text
    assert opened.json()["running"] is True
    assert health(port) == 200
    info = client.get("/api/auth/phone").json()
    assert info["access"]["enabled"] is True
    lan_urls = [a["url"] for a in info["addresses"] if a["kind"] in {"lan", "tailscale"}]
    assert all(url.startswith("http://") and url.endswith(f":{port}") for url in lan_urls)

    closed = client.put("/api/admin/phone-access", json={"enabled": False, "port": port})
    assert closed.json()["running"] is False
    with pytest.raises(urllib.error.URLError):
        health(port)
    events = security_events(client, "admin.phone_access_changed")
    assert [e["details"]["enabled"] for e in events] == [False, True]


def test_a_taken_port_is_refused_and_not_saved(
    client: TestClient, app: FastAPI, owner: dict, listener: lan.PhoneListener
) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        refused = client.put("/api/admin/phone-access", json={"enabled": True, "port": port})
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "port_in_use"
    assert str(port) in refused.json()["error"]["message"]
    with app.state.session_factory() as session:
        assert session.get(PhoneSettings, 1) is None
    assert listener.running is False


def test_only_super_admins_turn_phone_access_on(
    client: TestClient, app: FastAPI, workspace_id: str, listener: lan.PhoneListener
) -> None:
    add_member(app, workspace_id, MEMBER, "admin")
    member = TestClient(app)
    login_as(member, MEMBER)
    refused = member.put("/api/admin/phone-access", json={"enabled": True, "port": free_port()})
    assert refused.status_code == 403
    assert listener.running is False
    info = member.get("/api/auth/phone").json()
    assert info["manage"] is False
    assert info["access"]["enabled"] is False


def test_docker_installs_have_no_switch(
    client: TestClient, owner: dict, deployment: Callable[..., None]
) -> None:
    deployment("docker", public_url="https://thingprism.example.com")
    refused = client.put("/api/admin/phone-access", json={"enabled": True, "port": free_port()})
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "phone_access_unavailable"
    info = client.get("/api/auth/phone").json()
    assert info["access"] is None
    assert info["addresses"][0] == {
        "url": "https://thingprism.example.com",
        "kind": "public",
        "interface": "",
    }
    assert info["warning"] is None


def test_addresses_warn_when_a_phone_cannot_reach_them(app: FastAPI, settings: Settings, owner: dict) -> None:
    listener = app.state.phone_listener
    owner_id = uuid.UUID(owner["id"])
    docker = settings.model_copy(update={"deployment": "docker"})
    with app.state.session_factory() as session:
        user = identity.users_by_id(session, [owner_id])[owner_id]
        local = phone.phone_info(session, docker, listener, "http://127.0.0.1:8736", user)
        assert local.addresses == [] and local.warning == "loopback"
        reachable = phone.phone_info(session, docker, listener, "http://192.168.1.20:8736", user)
        assert [(a.url, a.kind) for a in reachable.addresses] == [("http://192.168.1.20:8736", "current")]
        desktop = phone.phone_info(session, settings, listener, "http://127.0.0.1:51234", user)
        assert desktop.addresses == [] and desktop.warning == "phone_access_off"


def test_phone_access_left_on_is_restored_at_startup(
    app: FastAPI, settings: Settings, owner: dict, listener: lan.PhoneListener
) -> None:
    port = free_port()
    with app.state.session_factory.begin() as session:
        session.add(PhoneSettings(id=1, enabled=True, port=port, updated_at=utcnow()))
    phone.restore(app.state.session_factory, settings, listener)
    assert listener.running and listener.port == port
    assert health(port) == 200
    docker_listener = lan.PhoneListener(app, forwarded_allow_ips="127.0.0.1")
    phone.restore(
        app.state.session_factory, settings.model_copy(update={"deployment": "docker"}), docker_listener
    )
    assert docker_listener.running is False


def test_access_settings_default_to_off(app: FastAPI) -> None:
    with app.state.session_factory() as session:
        assert phone.access_settings(session) == PhoneAccessIn(enabled=False, port=8736)


def test_addresses_are_classified() -> None:
    assert lan.classify("192.168.1.20") == "lan"
    assert lan.classify("10.0.0.5") == "lan"
    assert lan.classify("172.20.1.1") == "lan"
    assert lan.classify("100.101.102.103") == "tailscale"
    assert lan.classify("8.8.8.8") is None
    assert lan.classify("127.0.0.1") is None
    assert lan.classify("169.254.1.1") is None
    assert lan.classify("fe80::1") is None
    assert lan.classify("not an address") is None
    for found in lan.local_addresses():
        assert lan.classify(found.ip) == found.kind


# ---------------------------------------------------------------- the phone app at /m/


def test_the_phone_app_is_served_at_m(tmp_path: Path, settings: Settings) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "m" / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>web</html>")
    (dist / "m" / "index.html").write_text("<html>phone</html>")
    (dist / "m" / "assets" / "app.js").write_text("console.log('phone')")
    spa = create_app(settings.model_copy(update={"web_dist": dist}))

    with TestClient(spa) as client:
        assert client.get("/works").text == "<html>web</html>"
        assert client.get("/m/").text == "<html>phone</html>"
        assert client.get("/m/works/123").text == "<html>phone</html>"
        assert client.get("/m/pair?code=abc").text == "<html>phone</html>"
        assert client.get("/m/assets/app.js").text == "console.log('phone')"
        moved = client.get("/m", follow_redirects=False)
        assert moved.status_code == 308 and moved.headers["location"] == "/m/"
        page = client.get("/m/works")
        assert page.headers["cache-control"] == "no-cache"
        assert "script-src 'self'" in page.headers["content-security-policy"]
        # Without a phone build, /m/ paths are the web app's (its router shows 404).
        assert client.get("/mine").text == "<html>web</html>"


def test_csrf_still_applies_to_a_signed_in_phone(client: TestClient, app: FastAPI, owner: dict) -> None:
    phone_client = TestClient(app)
    assert phone_client.post("/api/auth/pair", json={"code": new_code(client)}).status_code == 200
    assert phone_client.post("/api/auth/pairing-codes").status_code == 403
    use_csrf(phone_client)
    assert phone_client.post("/api/auth/pairing-codes").status_code == 201
