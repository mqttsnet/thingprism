"""The service that says where a proxy comes out is asked through that proxy, which may be anybody's."""

import json
import socket
import threading

import pytest

from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.proxies.exit import ExitServiceError, find_exit, read_exit

from .proxy_fakes import http_proxy, site

SAID = {"ip": "203.0.113.24", "city": "A", "country": "US", "org": "AS1 X", "timezone": "America/New_York"}


def test_an_answer_without_end_is_not_kept() -> None:
    sent = [0]

    def endless(door: socket.socket) -> None:
        link, _ = door.accept()
        link.recv(65536)
        try:
            link.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n")
            while sent[0] < 700 * 2**20:
                link.sendall(b"x" * 65536)
                sent[0] += 65536
        except OSError:
            pass
        link.close()

    with socket.create_server(("127.0.0.1", 0)) as door:
        threading.Thread(target=endless, args=(door,), daemon=True).start()
        endpoint = ProxyEndpoint("http", "127.0.0.1", door.getsockname()[1], None, None)
        with pytest.raises(ExitServiceError):
            find_exit(endpoint, "http://exit.example/json")
    assert sent[0] < 20 * 2**20


@pytest.mark.parametrize("field", ["city", "org", "timezone", "country"])
def test_nothing_invisible_is_taken_over(field: str) -> None:
    """PostgreSQL takes no zero byte."""
    with site() as there, http_proxy(there.port) as proxy:
        there.replies["/json"] = (200, json.dumps(SAID | {field: "\x00U\u202e"}).encode())
        endpoint = ProxyEndpoint("http", "127.0.0.1", proxy.port, None, None)
        found = find_exit(endpoint, "http://exit.example/json")
    assert found.ip == SAID["ip"] and "\\x00" not in repr(found) and "\\u202e" not in repr(found)
    assert field != "country" or found.country is None


@pytest.mark.parametrize("ip", ["<script>", "a.example", "", None, 7, "203.0.113.24:80"])
def test_an_address_is_an_address(ip: object) -> None:
    with pytest.raises(ValueError):
        read_exit(SAID | {"ip": ip})
    assert read_exit(SAID | {"ip": "2001:DB8::1"}).ip == "2001:db8::1"
