"""The one rule for addresses that a user has typed in, tried with real connections on this machine."""

import asyncio
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from thingprism.integrations.web.addresses import AddressRefused, AddressRule

from .proxy_fakes import certificate, http_proxy, site

METADATA = "169.254.169.254"


def _resolver(*answers: list[str]) -> Callable[..., list[tuple[Any, ...]]]:
    """Gives one list after the other, and the last one for ever."""
    waiting = list(answers)

    def resolve(host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
        found = waiting.pop(0) if len(waiting) > 1 else waiting[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port)) for address in found]

    return resolve


def _code(rule: AddressRule, host: str) -> str:
    with pytest.raises(AddressRefused) as caught:
        rule.addresses(host, 80)
    return caught.value.code


@pytest.mark.parametrize(
    "address",
    [
        METADATA, "169.254.1.1", "fe80::1", "fe80::1%eth0", "100.100.100.200", "192.0.0.192", "fd00:ec2::254",
        "0.0.0.0", "::", "224.0.0.1", "255.255.255.255", "ff02::1",  # noqa: S104
        f"::ffff:{METADATA}", "2002:a9fe:a9fe::1", "64:ff9b::a9fe:a9fe",
    ],
)  # fmt: skip
@pytest.mark.parametrize("own_network", [True, False])
def test_some_addresses_never(address: str, own_network: bool) -> None:
    assert _code(AddressRule(own_network=own_network), address) == "address_never"
    named = AddressRule(own_network=own_network, resolver=_resolver([address]))
    assert _code(named, "innocent.example") == "address_never"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.8.8.8",
        "10.1.2.3",
        "172.31.0.1",
        "192.168.1.20",
        "100.64.0.7",
        "::1",
        "fd12::1",
        "::ffff:10.0.0.1",
    ],
)
def test_the_own_network_only_where_it_is_allowed(address: str) -> None:
    assert AddressRule().addresses(address, 80)
    assert _code(AddressRule(own_network=False), address) == "address_private"
    assert (
        _code(AddressRule(own_network=False, resolver=_resolver([address])), "nas.lan") == "address_private"
    )


@pytest.mark.parametrize("address", ["93.184.215.14", "2606:4700::1111", "172.32.0.1", "198.18.0.5"])
def test_the_internet_always(address: str) -> None:
    """198.18.0.5 is what a proxy program on the user's computer answers for every name."""
    assert AddressRule(own_network=False).addresses(address, 443) == [address]


def test_one_bad_address_spoils_the_name() -> None:
    assert _code(AddressRule(resolver=_resolver(["93.184.215.14", METADATA])), "x.example") == "address_never"
    assert _code(AddressRule(resolver=_resolver([])), "x.example") == "address_unknown"

    def broken(*_: Any, **__: Any) -> list[tuple[Any, ...]]:
        raise socket.gaierror

    assert _code(AddressRule(resolver=broken), "x.example") == "address_unknown"


# ------------------------------------------------------------------ clients, with real connections


def _get(rule: AddressRule, url: str, **options: Any) -> httpx2.Response:
    """Both kinds of client have to do the same."""
    with rule.client(timeout=5, **options) as client:
        answers: list[Any] = []
        for ask in (lambda: client.get(url), lambda: asyncio.run(_get_async(rule, url, options))):
            try:
                answers.append(ask())
            except httpx2.HTTPError as exc:
                answers.append(exc)
    assert type(answers[0]) is type(answers[1])
    if isinstance(answers[0], Exception):
        raise answers[0]
    return answers[0]


async def _get_async(rule: AddressRule, url: str, options: dict[str, Any]) -> httpx2.Response:
    async with rule.async_client(timeout=5, **options) as client:
        return await client.get(url)


def test_a_client_connects_only_where_it_may() -> None:
    with site() as web:
        url = f"http://named.example:{web.port}/"
        assert _get(AddressRule(resolver=_resolver(["127.0.0.1"])), url).text == "hello"
        assert web.requests[0][2]["host"] == f"named.example:{web.port}"  # the name stays the name
        before = len(web.requests)
        with pytest.raises(AddressRefused):
            _get(AddressRule(own_network=False, resolver=_resolver(["127.0.0.1"])), url)
        with pytest.raises(AddressRefused):
            _get(AddressRule(own_network=False), f"http://127.0.0.1:{web.port}/")
        assert len(web.requests) == before


def test_the_name_is_asked_once_and_not_again_for_the_connection() -> None:
    """What was checked is where it goes, whatever the name says a moment later."""
    asked: list[str] = []
    with site() as web:

        def changing(host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
            asked.append(host)
            return [(2, 1, 6, "", ("127.0.0.1" if len(asked) == 1 else METADATA, port))]

        with AddressRule(resolver=changing).client(timeout=5) as client:
            assert client.get(f"http://x.example:{web.port}/").text == "hello"
            assert asked == ["x.example"]


def test_the_next_address_is_tried_when_one_is_dead() -> None:
    with site() as web:
        rule = AddressRule(resolver=_resolver(["127.9.9.9", "127.0.0.1"]))
        with socket.socket() as reserved:  # nobody listens at 127.9.9.9 on the site's port
            reserved.bind(("127.0.0.1", 0))
            assert _get(rule, f"http://x.example:{web.port}/").text == "hello"


def test_redirects_are_not_followed() -> None:
    with site() as web:
        web.replies["/away"] = (302, b"")
        assert _get(AddressRule(), f"http://127.0.0.1:{web.port}/away").status_code == 302


def test_with_a_proxy_the_rule_is_about_the_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    with site() as web, http_proxy(web.port) as proxy:
        address = f"http://127.0.0.1:{proxy.port}"
        assert _get(AddressRule(), "http://site.test/", proxy=address).text == "hello"
        taken = len(proxy.heads)
        with pytest.raises(AddressRefused):
            _get(AddressRule(own_network=False), "http://site.test/", proxy=address)
        assert len(proxy.heads) == taken
        # This process's own settings must not lead around the account's proxy, or into one.
        monkeypatch.setenv("HTTP_PROXY", address)
        assert _get(AddressRule(), f"http://127.0.0.1:{web.port}/").text == "hello"
        assert len(proxy.heads) == taken


@pytest.mark.parametrize("kind", ["http", "socks5"])
def test_a_proxy_that_is_not_there_is_called_that(kind: str) -> None:
    with site() as web:
        with pytest.raises(httpx2.ConnectError):
            _get(AddressRule(), "http://127.0.0.1:1/")
        with pytest.raises(httpx2.ProxyError):
            _get(AddressRule(), f"http://127.0.0.1:{web.port}/", proxy=f"{kind}://127.0.0.1:1")
        assert not web.requests


def test_tls_still_checks_the_name(tmp_path: Path) -> None:
    """The connection goes to an address, but the certificate has to be the name's."""
    server, trusting = certificate(tmp_path, "right.example")
    rule = AddressRule(resolver=_resolver(["127.0.0.1"]))
    with site(server) as web:
        assert _get(rule, f"https://right.example:{web.port}/", verify=trusting).text == "hello"
        with pytest.raises(httpx2.ConnectError, match=r"(?i)certificate"):
            _get(rule, f"https://wrong.example:{web.port}/", verify=trusting)
        assert len(web.requests) == 2


def test_two_names_at_one_address_do_not_share_a_connection() -> None:
    """Behind one address of a big provider there are many services: the key of one must not go out on a
    connection that was opened for another."""
    with site() as web, AddressRule(resolver=_resolver(["127.0.0.1"])).client(timeout=5) as client:
        for name in ("a.example", "b.example", "a.example"):
            assert client.get(f"http://{name}:{web.port}/").text == "hello"
        origins = {str(c._origin) for c in client._transport._pool.connections}  # type: ignore[attr-defined]
        assert len(origins) == 2
