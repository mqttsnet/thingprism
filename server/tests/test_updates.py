"""Update checks: the release list from GitHub (scripted here), the policy super admins set, the
automatic check shared by server processes, and the installers offered to the desktop app."""

import dataclasses
from collections.abc import Iterator, Sequence
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.core.db import utcnow
from thingprism.integrations.web import releases
from thingprism.modules.updates import service
from thingprism.modules.updates.models import UpdateState

from .conftest import add_member, login_as


def _release(tag: str, *, prerelease: bool = False, draft: bool = False, assets: Sequence[str] = ()) -> dict:
    version = tag.removeprefix("v")
    return {
        "tag_name": tag,
        "name": f"ThingPrism {version}",
        "body": f"## 更新内容\n\n- {version} 的改动",
        "html_url": f"https://github.com/mqttsnet/thingprism/releases/tag/{tag}",
        "published_at": "2026-12-20T08:00:00Z",
        "prerelease": prerelease,
        "draft": draft,
        "assets": [
            {
                "name": name,
                "browser_download_url": f"https://github.com/mqttsnet/thingprism/releases/download/{tag}/{name}",
                "size": 1000,
            }
            for name in assets
        ],
    }


class FakeGitHub:
    """The releases API. ``status`` other than 200 answers with that error."""

    def __init__(self) -> None:
        self.releases: list[dict] = []
        self.status = 200
        self.requests: list[httpx2.Request] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx2.Response(self.status, json={"message": "API rate limit exceeded"})
        return httpx2.Response(200, json=self.releases)


@pytest.fixture
def github(app: FastAPI) -> Iterator[FakeGitHub]:
    fake = FakeGitHub()
    previous = app.state.update_context
    app.state.update_context = dataclasses.replace(
        previous, version="0.0.4", transport=httpx2.MockTransport(fake.handle)
    )
    yield fake
    app.state.update_context = previous


def _context(app: FastAPI, **changes: Any) -> service.Context:
    return dataclasses.replace(app.state.update_context, **changes)


def test_versions_order_like_semantic_versioning() -> None:
    ordered = ["0.0.4", "0.0.5-rc.1", "0.0.5-rc.2", "0.0.5-rc.10", "0.0.5", "0.1.0", "1.0.0"]
    keys = [releases.version_key(v) for v in ordered]
    assert keys == sorted(keys)  # type: ignore[type-var]
    assert releases.is_newer("v0.0.5", "0.0.4")
    assert not releases.is_newer("0.0.4", "0.0.4")
    assert not releases.is_newer("0.0.5-rc.1", "0.0.5")
    assert not releases.is_newer("nightly", "0.0.4")
    assert releases.version_key("1.2") is None


BILINGUAL = """<!-- install -->
## Desktop apps

| Platform | File |
| --- | --- |
| macOS | ThingPrism_0.0.5_aarch64.dmg |
<!-- /install -->

<!-- lang:zh-CN -->
## 更新内容

- 版本更新提醒
<!-- lang:en -->
## What's new

- Update reminders
<!-- lang:* -->

## What's Changed
* updates: tell super admins about new releases by @someone in #37
"""


def test_release_notes_are_split_by_language() -> None:
    notes, by_language = releases.split_notes(BILINGUAL)
    assert list(by_language) == ["zh-CN", "en"]
    changes = "## What's Changed\n* updates: tell super admins about new releases by @someone in #37"
    assert by_language["zh-CN"] == f"## 更新内容\n\n- 版本更新提醒\n\n{changes}"
    assert "What's new" not in by_language["zh-CN"] and "更新内容" not in by_language["en"]
    assert by_language["en"].startswith("## What's new") and by_language["en"].endswith("in #37")
    # Without a language: every part, never the install steps or the markers.
    assert "更新内容" in notes and "What's new" in notes and "What's Changed" in notes
    assert "Desktop apps" not in notes and "<!--" not in notes

    # Notes without markers are for everyone, as published.
    assert releases.split_notes("## Fixes\r\n\r\n- one") == ("## Fixes\n\n- one", {})
    # An inline comment is text, not a marker.
    assert releases.split_notes("see <!-- lang:en --> here") == ("see <!-- lang:en --> here", {})


def test_owner_checks_for_a_new_release(client: TestClient, owner: dict, github: FakeGitHub) -> None:
    status = client.get("/api/updates").json()
    assert status["current_version"] == "0.0.4"
    assert status["interval"] == "daily" and status["channel"] == "stable"
    assert status["enabled"] and status["latest"] is None and not status["update_available"]
    assert github.requests == []  # opening the page does not ask GitHub

    github.releases = [
        _release("v0.0.6-rc.1", prerelease=True),
        _release("v0.0.5"),
        _release("v0.0.7", draft=True),
        _release("nightly"),
        _release("v0.0.4"),
    ]
    status = client.post("/api/updates/check").json()
    assert status["update_available"] and not status["skipped"]
    latest = status["latest"]
    assert latest["version"] == "0.0.5" and not latest["prerelease"]
    assert latest["notes"].startswith("## 更新内容")
    assert latest["url"].endswith("/releases/tag/v0.0.5")
    assert status["checked_at"] and status["error"] is None
    # Docker and source installs are updated by the deployer, not offered installers.
    assert status["downloads"] == []

    request = github.requests[-1]
    assert request.headers["user-agent"].startswith("ThingPrism/0.0.4")
    assert dict(request.url.params) == {"per_page": "30"}

    # Pressed again right away: the result just fetched, no second request.
    client.post("/api/updates/check")
    assert len(github.requests) == 1


def test_skipping_a_version_waits_for_the_next(
    client: TestClient, owner: dict, github: FakeGitHub, app: FastAPI
) -> None:
    github.releases = [_release("v0.0.5")]
    client.post("/api/updates/check")
    status = client.put(
        "/api/updates/settings", json={"interval": "weekly", "channel": "stable", "skipped_version": "0.0.5"}
    ).json()
    assert status["skipped"] and not status["update_available"]
    assert status["skipped_version"] == "0.0.5" and status["interval"] == "weekly"

    github.releases = [_release("v0.0.6"), _release("v0.0.5")]
    _forget_last_check(app)
    status = client.post("/api/updates/check").json()
    assert status["latest"]["version"] == "0.0.6"
    assert status["update_available"] and not status["skipped"]


def test_the_notes_come_in_each_language(client: TestClient, owner: dict, github: FakeGitHub) -> None:
    github.releases = [{**_release("v0.0.5"), "body": BILINGUAL}]
    latest = client.post("/api/updates/check").json()["latest"]
    assert set(latest["notes_by_language"]) == {"zh-CN", "en"}
    assert latest["notes_by_language"]["en"].startswith("## What's new")
    assert "Desktop apps" not in latest["notes"]


def test_preview_channel_offers_release_candidates(
    client: TestClient, owner: dict, github: FakeGitHub
) -> None:
    github.releases = [_release("v0.0.6-rc.2", prerelease=True), _release("v0.0.5")]
    client.post("/api/updates/check")
    status = client.put("/api/updates/settings", json={"interval": "daily", "channel": "preview"}).json()
    # The newest release depends on the channel, so the other channel's result is not shown.
    assert status["latest"] is None and status["checked_at"] is None
    assert status["next_check_at"] is not None

    status = client.post("/api/updates/check").json()
    assert status["latest"]["version"] == "0.0.6-rc.2" and status["latest"]["prerelease"]
    assert status["update_available"]


def test_an_up_to_date_server_has_nothing_to_offer(
    client: TestClient, owner: dict, github: FakeGitHub, app: FastAPI
) -> None:
    github.releases = [_release("v0.0.4"), _release("v0.0.3")]
    status = client.post("/api/updates/check").json()
    assert status["latest"]["version"] == "0.0.4"
    assert not status["update_available"]

    github.releases = []
    _forget_last_check(app)
    assert client.post("/api/updates/check").json()["latest"] is None


def test_a_failed_check_says_why_and_keeps_the_last_result(
    client: TestClient, owner: dict, github: FakeGitHub, app: FastAPI
) -> None:
    github.releases = [_release("v0.0.5")]
    client.post("/api/updates/check")
    github.status = 403
    _forget_last_check(app)
    status = client.post("/api/updates/check").json()
    assert status["error"]["code"] == "rate_limited"
    assert "GitHub" in status["error"]["message"]
    assert status["latest"]["version"] == "0.0.5" and status["update_available"]

    def unreachable(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route to host", request=request)

    app.state.update_context = _context(app, transport=httpx2.MockTransport(unreachable))
    _forget_last_check(app)
    status = client.post("/api/updates/check").json()
    assert status["error"]["code"] == "unreachable"

    github.status = 200
    app.state.update_context = _context(app, transport=httpx2.MockTransport(github.handle))
    _forget_last_check(app)
    assert client.post("/api/updates/check").json()["error"] is None


def test_the_deployer_can_turn_checking_off(
    client: TestClient, owner: dict, github: FakeGitHub, app: FastAPI
) -> None:
    app.state.update_context = _context(app, enabled=False)
    status = client.get("/api/updates").json()
    assert not status["enabled"] and status["next_check_at"] is None
    response = client.post("/api/updates/check")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "update_check_disabled"
    assert not service.run_due(app.state.session_factory, app.state.update_context)
    assert github.requests == []


def test_only_super_admins_see_updates(
    client: TestClient, workspace_id: str, github: FakeGitHub, app: FastAPI
) -> None:
    add_member(app, workspace_id, "admin@example.com", "admin")
    login_as(client, "admin@example.com")
    assert client.get("/api/updates").status_code == 403
    assert client.post("/api/updates/check").status_code == 403
    assert (
        client.put("/api/updates/settings", json={"interval": "off", "channel": "stable"}).status_code == 403
    )
    assert github.requests == []


def test_one_process_makes_the_automatic_check(app: FastAPI, github: FakeGitHub) -> None:
    factory = app.state.session_factory
    ctx = app.state.update_context
    github.releases = [_release("v0.0.5")]
    now = utcnow()

    # Never checked: the first look schedules a check a minute later.
    assert not service.run_due(factory, ctx, now)
    with factory() as session:
        due = session.get(UpdateState, 1).next_check_at
    assert due is not None and timedelta(0) < due - now <= service.FIRST_CHECK
    assert not service.run_due(factory, ctx, now + timedelta(seconds=30))
    assert github.requests == []

    # Two processes look when it is due: one claims it.
    later = now + timedelta(minutes=2)
    with factory.begin() as session:
        first = service.claim_due(session, later)
    with factory.begin() as session:
        second = service.claim_due(session, later)
    assert first == "stable" and second is None

    # The claimer never finished (it died); the lease runs out and the next look checks.
    assert service.run_due(factory, ctx, later + service.LEASE + timedelta(seconds=1))
    assert len(github.requests) == 1
    with factory() as session:
        row = session.get(UpdateState, 1)
        assert row.latest["version"] == "0.0.5"
        assert row.next_check_at - row.checked_at == timedelta(days=1)


def test_automatic_checks_follow_the_interval(
    client: TestClient, owner: dict, app: FastAPI, github: FakeGitHub
) -> None:
    factory = app.state.session_factory
    ctx = app.state.update_context
    client.post("/api/updates/check")
    with factory() as session:
        checked = session.get(UpdateState, 1).checked_at

    status = client.put("/api/updates/settings", json={"interval": "weekly", "channel": "stable"}).json()
    with factory() as session:
        assert session.get(UpdateState, 1).next_check_at == checked + timedelta(days=7)
    assert status["next_check_at"] is not None
    assert not service.run_due(factory, ctx, checked + timedelta(days=6))

    status = client.put("/api/updates/settings", json={"interval": "off", "channel": "stable"}).json()
    assert status["next_check_at"] is None
    assert not service.run_due(factory, ctx, checked + timedelta(days=30))
    assert len(github.requests) == 1

    # A failed automatic check tries again within the hour, not a whole interval later.
    client.put("/api/updates/settings", json={"interval": "daily", "channel": "stable"})
    github.status = 502
    assert service.run_due(factory, ctx, checked + timedelta(days=2))
    with factory() as session:
        row = session.get(UpdateState, 1)
        assert row.error_code == "unavailable"
        assert row.next_check_at - row.checked_at == service.RETRY


@pytest.fixture
def announced(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    heard: list[str] = []
    monkeypatch.setattr(service, "_announcers", [])
    service.on_new_release(lambda session, release: heard.append(release.version))
    return heard


def test_each_newer_release_is_announced_once(
    client: TestClient, owner: dict, github: FakeGitHub, app: FastAPI, announced: list[str]
) -> None:
    factory = app.state.session_factory
    ctx = app.state.update_context
    github.releases = [_release("v0.0.4")]
    client.post("/api/updates/check")
    assert announced == []  # nothing newer than this server

    github.releases = [_release("v0.0.5"), _release("v0.0.4")]
    _forget_last_check(app)
    client.post("/api/updates/check")
    assert service.run_due(factory, ctx, utcnow() + timedelta(days=2))
    assert announced == ["0.0.5"]  # found twice, announced once

    # Skipped before it was found: not announced. A newer one is.
    client.put(
        "/api/updates/settings", json={"interval": "daily", "channel": "stable", "skipped_version": "0.0.6"}
    )
    github.releases = [_release("v0.0.6")]
    _forget_last_check(app)
    client.post("/api/updates/check")
    github.releases = [_release("v0.0.7"), _release("v0.0.6")]
    _forget_last_check(app)
    client.post("/api/updates/check")
    assert announced == ["0.0.5", "0.0.7"]


def test_a_failed_announcement_keeps_the_check(
    client: TestClient, owner: dict, github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(session: Any, release: Any) -> None:
        raise RuntimeError("mail server down")

    monkeypatch.setattr(service, "_announcers", [broken])
    github.releases = [_release("v0.0.5")]
    status = client.post("/api/updates/check").json()
    assert status["latest"]["version"] == "0.0.5" and status["update_available"]


@pytest.mark.parametrize(
    ("system", "machine", "expected"),
    [
        ("Darwin", "arm64", ["ThingPrism_0.0.5_aarch64.dmg"]),
        ("Darwin", "x86_64", ["ThingPrism_0.0.5_x64.dmg"]),
        ("Windows", "AMD64", ["ThingPrism_0.0.5_x64-setup.exe", "ThingPrism_0.0.5_x64_en-US.msi"]),
        (
            "Linux",
            "aarch64",
            [
                "ThingPrism_0.0.5_aarch64.AppImage",
                "ThingPrism_0.0.5_arm64.deb",
                "ThingPrism-0.0.5-1.aarch64.rpm",
            ],
        ),
        ("FreeBSD", "amd64", []),
    ],
)
def test_the_desktop_app_is_offered_its_installers(
    client: TestClient,
    owner: dict,
    github: FakeGitHub,
    app: FastAPI,
    system: str,
    machine: str,
    expected: list[str],
) -> None:
    github.releases = [
        _release(
            "v0.0.5",
            assets=[
                "ThingPrism_0.0.5_aarch64.dmg",
                "ThingPrism_0.0.5_x64.dmg",
                "ThingPrism_0.0.5_x64-setup.exe",
                "ThingPrism_0.0.5_x64_en-US.msi",
                "ThingPrism_0.0.5_amd64.deb",
                "ThingPrism_0.0.5_arm64.deb",
                "ThingPrism-0.0.5-1.x86_64.rpm",
                "ThingPrism-0.0.5-1.aarch64.rpm",
                "ThingPrism_0.0.5_amd64.AppImage",
                "ThingPrism_0.0.5_aarch64.AppImage",
                "SHA256SUMS.txt",
            ],
        )
    ]
    app.state.update_context = _context(app, deployment="desktop", system=system, machine=machine)
    status = client.post("/api/updates/check").json()
    assert [d["name"] for d in status["downloads"]] == expected
    assert all(d["url"].startswith("https://github.com/") for d in status["downloads"])
    kinds = {
        "dmg": ".dmg",
        "setup-exe": "-setup.exe",
        "msi": ".msi",
        "appimage": ".AppImage",
        "deb": ".deb",
        "rpm": ".rpm",
    }
    assert all(d["name"].endswith(kinds[d["kind"]]) for d in status["downloads"])


def _forget_last_check(app: FastAPI) -> None:
    """Let 检查更新 ask again at once (it reuses a result fetched seconds ago)."""
    with app.state.session_factory.begin() as session:
        row = session.get(UpdateState, 1)
        row.checked_at = row.checked_at - timedelta(minutes=1)
