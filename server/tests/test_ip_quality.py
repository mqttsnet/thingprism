"""What the IP quality sites say, in one shape. No test talks to a real site."""

from typing import Any

import httpx2
import pytest

from thingprism.integrations.ip_quality import DEFAULT, SOURCES, QualityError, answering, page_url
from thingprism.integrations.ip_quality.proxycheck import SOURCE as PROXYCHECK

IP = "203.0.113.24"


def _answer(**changes: Any) -> dict[str, Any]:
    marks = {
        "proxy": False,
        "vpn": True,
        "compromised": False,
        "scraper": False,
        "tor": False,
        "hosting": True,
        "risk": 29,
        "confidence": 100,
    }
    return {
        "status": "ok",
        IP: {
            "network": {"asn": "AS64500", "provider": "Example", "type": "Hosting"},
            "location": {"country_code": "US"},
            "detections": marks | changes,
        },
        "query_time": 4,
    }


def _ask(status: int, body: Any, seen: list[httpx2.Request] | None = None) -> Any:
    def handle(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(body, Exception):
            raise body
        if isinstance(body, str):
            return httpx2.Response(status, text=body)
        return httpx2.Response(status, json=body)

    return PROXYCHECK.look_up(IP, transport=httpx2.MockTransport(handle))


def test_the_risk_is_turned_around_and_only_the_address_is_sent() -> None:
    seen: list[httpx2.Request] = []
    found = _ask(200, _answer(), seen)
    assert (found.score, found.type) == (71, "datacenter")
    assert (found.vpn, found.open_proxy, found.tor, found.abuse) == (True, False, False, False)
    # It does not say these, so they stay unknown.
    assert found.native is None and found.human_percent is None
    (request,) = seen
    assert str(request.url) == f"https://proxycheck.io/v3/{IP}" and not request.content
    assert request.headers["user-agent"] == "ThingPrism" and "cookie" not in request.headers


@pytest.mark.parametrize(
    ("changes", "score", "abuse"),
    [
        ({"risk": 0}, 100, False),
        ({"risk": 100, "scraper": True}, 0, True),
        ({"risk": None}, None, False),
        ({"risk": 140}, None, False),
        ({"risk": True}, None, False),
        ({"compromised": None, "scraper": None}, 71, None),
    ],
)
def test_what_it_does_not_say_is_unknown(
    changes: dict[str, Any], score: int | None, abuse: bool | None
) -> None:
    found = _ask(200, _answer(**changes))
    assert (found.score, found.abuse) == (score, abuse)


def test_an_unknown_type_of_network_is_unknown() -> None:
    body = _answer()
    for network in (None, {}, {"type": None}, {"type": "Satellite"}):
        body[IP]["network"] = network
        assert _ask(200, body).type is None


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (429, {"status": "denied", "message": "limit reached"}, "quality_limit"),
        (200, {"status": "denied", "message": "limit reached"}, "quality_limit"),
        (403, "no", "quality_limit"),
        (500, "oops", "quality_unavailable"),
        (400, {"status": "error"}, "quality_unavailable"),
        (200, "<html>", "quality_changed"),
        (200, {"status": "ok"}, "quality_changed"),
        (200, {"status": "ok", IP: {"risk": 3}}, "quality_changed"),
        (200, [], "quality_changed"),
        (200, httpx2.ConnectError("no route"), "quality_unavailable"),
        (200, httpx2.ReadTimeout("slow"), "quality_unavailable"),
    ],
)
def test_refusals_and_changes_are_named(status: int, body: Any, code: str) -> None:
    with pytest.raises(QualityError) as caught:
        _ask(status, body)
    assert caught.value.code == code and caught.value.text


def test_sites_without_an_interface_are_never_asked() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError(f"asked {request.url}")

    for name in ("coffee", "ipinfo_cv"):
        source = SOURCES[name]
        assert not source.automatic
        with pytest.raises(QualityError) as caught:
            source.look_up(IP, transport=httpx2.MockTransport(handle))
        assert caught.value.code == "quality_no_api"
        # The automatic score then comes from the site that answers programs.
        assert answering(name) is SOURCES["proxycheck"]
    assert DEFAULT == "coffee" and answering("gone") is answering("proxycheck") is SOURCES["proxycheck"]


def test_pages_can_be_opened_for_every_site() -> None:
    assert page_url(SOURCES["coffee"], IP) == f"https://ip.net.coffee/ip/{IP}"
    assert page_url(SOURCES["ipinfo_cv"], IP) == f"https://ipinfo.cv/ip/{IP}"
    assert page_url(SOURCES["proxycheck"], "2001:db8::1") == "https://proxycheck.io/threats/2001%3Adb8%3A%3A1"
    for name, source in SOURCES.items():
        assert source.id == name and source.name and source.description and "{ip}" in source.page
