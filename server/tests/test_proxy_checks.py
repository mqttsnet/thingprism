"""Pasting proxies, looking up their exit, trying the vendors' hosts and finding local ones."""

import json
import socket
import ssl
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.proxies import ProxyEndpoint, ProxyError
from thingprism.integrations.proxies import device as device_check
from thingprism.integrations.proxies.countries import LANGUAGES, is_zone, language_of, zone_of
from thingprism.integrations.proxies.exit import ExitServiceError, find_exit, read_exit
from thingprism.integrations.proxies.local import find_local
from thingprism.integrations.proxies.paste import parse_lines
from thingprism.integrations.proxies.reach import fault, latency, reach

from .proxy_fakes import PASSWORD, USER, Site, certificate, free_port, http_proxy, site, socks_proxy

ANSWER = {
    "ip": "203.0.113.24",
    "city": "Los Angeles",
    "region": "California",
    "country": "US",
    "org": "AS64500 Example Hosting",
    "timezone": "America/Los_Angeles",
}


@pytest.fixture
def web() -> Iterator[Site]:
    with site() as state:
        state.replies["/json"] = (200, json.dumps(ANSWER).encode())
        yield state


# ---------------------------------------------------------------- pasting


@pytest.mark.parametrize(
    ("line", "kind", "host", "port", "username", "password", "name"),
    [
        ("proxy.example:8000", "http", "proxy.example", 8000, None, None, None),
        ("Proxy.Example:8000:u1:p:1", "http", "proxy.example", 8000, "u1", "p:1", None),
        ("u1:p@1@proxy.example:8000", "http", "proxy.example", 8000, "u1", "p@1", None),
        ("u1:secret:proxy.example:8000", "http", "proxy.example", 8000, "u1", "secret", None),
        ("proxy.example:8000@u1:secret", "http", "proxy.example", 8000, "u1", "secret", None),
        ("socks5://u1:p%40ss@proxy.example:1080/", "socks5", "proxy.example", 1080, "u1", "p@ss", None),
        (
            "socks5h://proxy.example:1080#%E4%B8%9C%E4%BA%AC",
            "socks5",
            "proxy.example",
            1080,
            None,
            None,
            "东京",
        ),
        ("https://proxy.example:443#LA 1", "https", "proxy.example", 443, None, None, "LA 1"),
        ("http://u1:a#b@proxy.example:80", "http", "proxy.example", 80, "u1", "a#b", None),
        ("203.0.113.5\t8000\tu1\tsecret", "http", "203.0.113.5", 8000, "u1", "secret", None),
        ("203.0.113.5, 8000, u1, secret", "http", "203.0.113.5", 8000, "u1", "secret", None),
        ("203.0.113.5:8000 u1:secret", "http", "203.0.113.5", 8000, "u1", "secret", None),
        ("203.0.113.5:8000|u1|secret", "http", "203.0.113.5", 8000, "u1", "secret", None),
        ("203.0.113.5:1080", "socks5", "203.0.113.5", 1080, None, None, None),
        ("[2001:db8::1]:8080:u1:secret", "http", "2001:db8::1", 8080, "u1", "secret", None),
        ("http://[2001:db8::1]:8080", "http", "2001:db8::1", 8080, None, None, None),
    ],
)
def test_every_usual_shape_is_read(
    line: str, kind: str, host: str, port: int, username: str | None, password: str | None, name: str | None
) -> None:
    (found,) = parse_lines(line)
    assert found.error is None and found.endpoint is not None
    e = found.endpoint
    assert (e.kind, e.host, e.port, e.username, e.password) == (kind, host, port, username, password)
    assert found.name == name and found.kind_known == ("://" in line)
    if password:
        assert password not in found.text


def test_a_pasted_list_keeps_line_numbers_and_explains_what_it_cannot_read() -> None:
    text = "# from my shop\n\nproxy.example:8000\nvmess://abc\nproxy.example\nproxy.example:99999:u1:hunter22\n@:\n"
    found = parse_lines(text)
    assert [f.line for f in found] == [3, 4, 5, 6, 7]
    unreadable = "proxy_line_unreadable"
    assert [f.error for f in found] == [None, "proxy_line_kind", unreadable, unreadable, unreadable]
    assert all(f.endpoint is None for f in found[1:])
    assert "hunter22" not in found[3].text


# ---------------------------------------------------------------- countries


def test_language_and_time_zone_of_a_country() -> None:
    assert language_of("us") == "en-US" and language_of("SG") == "en-SG" and language_of("ZZ") is None
    assert zone_of("SG") == "Asia/Singapore" and zone_of("JP", "Asia/Tokyo") == "Asia/Tokyo"
    # Several zones: only the service can say which one, a guess would be wrong.
    assert zone_of("US") is None and zone_of("US", "America/New_York") == "America/New_York"
    assert zone_of("JP", "Moon/Base") == "Asia/Tokyo" and zone_of(None) is None
    assert is_zone("Europe/London") and not is_zone("../etc/passwd")
    assert all(tag.endswith(f"-{country}") for country, tag in LANGUAGES.items())


# ---------------------------------------------------------------- exit


def test_the_exit_has_place_provider_zone_and_language(web: Site) -> None:
    with socks_proxy(web.port, auth=True) as proxy:
        endpoint = ProxyEndpoint("socks5", "127.0.0.1", proxy.port, USER, PASSWORD)
        found = find_exit(endpoint, "http://check.test/json")
    assert (found.ip, found.country, found.city) == ("203.0.113.24", "US", "Los Angeles")
    assert (found.isp, found.timezone, found.locale) == ("Example Hosting", "America/Los_Angeles", "en-US")
    assert proxy.asked == ["check.test:80"]
    _, _, headers, body = web.requests[0]
    assert USER not in str(headers) and not body  # nothing about the user goes out


def test_missing_parts_of_the_exit_stay_unknown() -> None:
    found = read_exit({"ip": "203.0.113.9", "country": "", "timezone": 5})
    assert (found.country, found.city, found.isp, found.timezone, found.locale) == (None,) * 5
    for useless in ({}, {"ip": ""}, [], "203.0.113.9", {"ip": 4}):
        with pytest.raises(ValueError, match="no address"):
            read_exit(useless)


def test_a_broken_information_service_is_not_the_proxys_fault(web: Site) -> None:
    with http_proxy(web.port) as proxy:
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port)
        web.replies["/json"] = (429, b"{}")
        with pytest.raises(ExitServiceError, match="429"):
            find_exit(endpoint, "http://check.test/json")
        for body in (b"<html>", b"[]", b'{"ip": null}'):
            web.replies["/json"] = (200, body)
            with pytest.raises(ExitServiceError):
                find_exit(endpoint, "http://check.test/json")
        with http_proxy(web.port, auth=True) as closed, pytest.raises(ProxyError) as caught:
            find_exit(ProxyEndpoint("http", "127.0.0.1", closed.port), "http://check.test/json")
        assert caught.value.code == "proxy_auth"
        proxy.refuse = 502
        with pytest.raises(ProxyError) as caught:
            find_exit(endpoint, "https://check.test/json")
        assert caught.value.code == "target_unreachable"


# ---------------------------------------------------------------- reach


def test_only_a_finished_tls_connection_counts_as_reached(tmp_path: Path) -> None:
    server, trusting = certificate(tmp_path, "good.test")
    with site(server) as web, http_proxy(web.port) as proxy:
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port)
        found = reach(endpoint, ["good.test", "wrong-name.test", "good.test"], tls=trusting)
        assert list(found) == ["good.test", "wrong-name.test"]
        assert latency(found) == found["good.test"].latency_ms and fault(found) is None
        bad = found["wrong-name.test"]
        assert bad.latency_ms is None and bad.error and "证书" in bad.error.text
        assert proxy.asked and not web.requests  # connected, but nothing was asked
        # An untrusted certificate: the proxy may be reading along.
        assert fault(reach(endpoint, ["good.test"])) is not None


def test_a_dead_or_silent_proxy_is_told_from_one_that_cannot_reach_a_host() -> None:
    dead = reach(ProxyEndpoint("http", "127.0.0.1", free_port()), ["a.test", "b.test"])
    error = fault(dead)
    assert latency(dead) is None and error and error.code == "proxy_unreachable" and error.is_proxy_fault
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]
        error = fault(reach(ProxyEndpoint("socks5", "127.0.0.1", port), ["a.test"], timeout=0.3))
        assert error and error.code == "proxy_timeout"
    with socks_proxy(1) as proxy:
        proxy.refuse = 5
        error = fault(reach(ProxyEndpoint("socks5", "127.0.0.1", proxy.port), ["a.test"]))
        assert error and error.code == "target_unreachable" and not error.is_proxy_fault
    assert fault({}) is None and latency({}) is None


# ---------------------------------------------------------------- on the user's computer


def _payload(kind: str, port: int, **more: Any) -> dict[str, Any]:
    endpoint = {"kind": kind, "host": "127.0.0.1", "port": port, "username": None, "password": None}
    return {"endpoint": endpoint, **more}


def test_the_device_command_answers_in_json(
    web: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server, trusting = certificate(tmp_path, "good.test")
    monkeypatch.setattr(ssl, "create_default_context", lambda *_, **__: trusting)
    with site(server) as vendor, http_proxy(vendor.port) as proxy, http_proxy(web.port) as other:
        out = device_check.check(_payload("http", proxy.port, hosts=["good.test", "bad.test"]))
        assert out["error"] is None and out["exit"] is None
        assert out["reach"]["good.test"] == out["latency_ms"] > 0 and out["reach"]["bad.test"] is None
        # No vendor answers there, but the exit does: the proxy works.
        payload = _payload(
            "http", other.port, hosts=["good.test"], exit=True, check_url="http://check.test/json"
        )
        out = device_check.check(payload)
        assert out["error"] is None and out["exit"]["timezone"] == "America/Los_Angeles"
        assert out["latency_ms"] is None and out["reach"] == {"good.test": None}
        json.dumps(out)
    out = device_check.check(_payload("http", free_port(), hosts=["good.test"], exit=True))
    assert out["error"]["code"] == "proxy_unreachable" and out["exit"] is None


def test_running_local_proxies_are_found_and_web_servers_are_not(web: Site) -> None:
    with http_proxy(web.port, auth=True) as http, socks_proxy(web.port) as socks:
        found = find_local(
            [socks.port, web.port, free_port(), http.port],
            system={"http": f"http://127.0.0.1:{http.port}", "https": "http://proxy.example:8000", "no": "*"},
        )
    assert [(p.kind, p.port, p.is_system) for p in found] == [
        ("http", http.port, True),
        ("socks5", socks.port, False),
    ]
    assert not http.asked and not socks.asked
