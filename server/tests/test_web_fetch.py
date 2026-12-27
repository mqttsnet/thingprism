"""Reading a page someone pointed at: only public addresses, whatever the name or a redirect says."""

import socket
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest

from thingprism.integrations.web import fetch


@dataclass
class FakeWeb:
    """Pages by URL. Every host resolves to a public address except the ones listed in ``private``."""

    pages: dict[str, tuple[int, str, bytes | str]] = field(default_factory=dict)
    private: dict[str, str] = field(default_factory=dict)
    seen: list[httpx2.Request] = field(default_factory=list)

    def resolve(self, host: str, port: int, **_: Any) -> list[tuple[Any, ...]]:
        address = self.private.get(host, "93.184.216.34")
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (address, port))]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        url = f"{request.url.scheme}://{request.headers['host']}{request.url.raw_path.decode()}"
        if url not in self.pages:
            return httpx2.Response(404, text="not found")
        status, media_type, content = self.pages[url]
        headers = {"content-type": media_type}
        if 300 <= status < 400:
            headers["location"] = str(content)
            return httpx2.Response(status, headers=headers)
        return httpx2.Response(status, headers=headers, content=content)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.5",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104 - an address that must be refused
        "::1",
        "fd00::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
    ],
)
def test_only_public_addresses_are_read(address: str) -> None:
    web = FakeWeb(private={"internal.example": address})
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page(
            "http://internal.example/admin", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
        )
    assert error.value.code == "not_public"
    assert web.seen == []


def test_a_redirect_cannot_reach_a_private_address() -> None:
    web = FakeWeb(private={"metadata.internal": "169.254.169.254"})
    web.pages["https://example.com/go"] = (302, "text/html", "http://metadata.internal/latest")
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page(
            "https://example.com/go", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
        )
    assert error.value.code == "not_public"
    assert len(web.seen) == 1


def test_fetch_connects_to_the_checked_address_and_follows_redirects() -> None:
    web = FakeWeb()
    web.pages["https://example.com/old"] = (301, "text/html", "/new")
    web.pages["https://example.com/new"] = (200, "text/html; charset=utf-8", "<p>正文</p>".encode())

    page = fetch.fetch_page(
        "https://example.com/old#top", resolver=web.resolve, transport=httpx2.MockTransport(web.handle)
    )

    assert page.url == "https://example.com/new"
    assert page.media_type == "text/html"
    assert page.content == "<p>正文</p>".encode()
    assert [r.url.host for r in web.seen] == ["93.184.216.34", "93.184.216.34"]
    assert web.seen[0].headers["host"] == "example.com"
    assert web.seen[0].extensions["sni_hostname"] == "example.com"


def test_fetch_errors() -> None:
    web = FakeWeb()
    transport = httpx2.MockTransport(web.handle)
    web.pages["https://example.com/big"] = (200, "text/html", b"x" * 2048)
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://example.com/big", resolver=web.resolve, transport=transport, max_bytes=1024)
    assert error.value.code == "too_large"
    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://example.com/missing", resolver=web.resolve, transport=transport)
    assert "不存在" in error.value.message
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "https://user:pw@example.com/"):
        with pytest.raises(fetch.FetchError) as error:
            fetch.fetch_page(bad, resolver=web.resolve, transport=transport)
        assert error.value.code == "invalid_url"

    def no_such_host(*_args: Any, **_kwargs: Any) -> list[Any]:
        raise socket.gaierror("nope")

    with pytest.raises(fetch.FetchError) as error:
        fetch.fetch_page("https://nowhere.example/", resolver=no_such_host, transport=transport)
    assert error.value.code == "unresolvable"
