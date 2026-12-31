"""An API key account before it is used: the address the user typed, and whether the key works."""

import ipaddress
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx2

from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.web.addresses import AddressRule

from .errors import UpstreamFailure, connection_failure
from .reading_errors import is_page
from .upstream import Upstream

_LOCAL_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa", ".localhost")
TIMEOUT = 20.0


class InvalidBaseURL(ValueError):
    """The message is Chinese and can be shown."""


def normalize_base_url(value: str) -> str:
    """Check the address of a service as the user typed it.

    Plain HTTP is accepted only for this computer and the local network (Ollama, a container), so a
    key never crosses the internet unencrypted.
    """
    url = value.strip().rstrip("/")
    error = InvalidBaseURL("请输入完整的服务地址，例如 https://api.example.com/v1")
    if not url.isascii() or not url.isprintable() or " " in url or "\\" in url or len(url) > 2000:
        raise error
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise error from None
    if (
        parts.scheme not in {"http", "https"}
        or not host
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or port == 0
    ):
        raise error
    if parts.scheme == "http" and not is_local_host(host):
        raise InvalidBaseURL("互联网上的服务请使用 HTTPS；本机、局域网和容器内的服务可以用 HTTP")
    return url


def is_local_host(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        name = host.lower().rstrip(".")
        return name == "localhost" or "." not in name or name.endswith(_LOCAL_SUFFIXES)
    return address.is_private or address.is_loopback or address.is_link_local


def check_key(
    upstream: Upstream,
    base_url: str | None,
    key: str,
    proxy: ProxyEndpoint | None,
    *,
    options: Mapping[str, Any] | None = None,
    addresses: AddressRule | None = None,
    transport: httpx2.BaseTransport | None = None,
) -> UpstreamFailure | None:
    """Try a key by asking for the list of models, which costs nothing. ``None``: it works. What is wrong
    says ``trying.what_is_wrong``.

    ``addresses``: what this installation may reach.

    A service without such a list answers 404, or with nothing in it: that comes back as ``no_list``, and
    whether the key is good shows with the first request. A web page is no such answer: then the address leads
    to something for people, unless whoever owns it knows better.
    """
    vendor = upstream.configured(options or {})
    try:
        with (
            httpx2.Client(transport=transport)
            if transport is not None
            else (addresses or AddressRule()).client(proxy=proxy.url if proxy else None, timeout=TIMEOUT)
        ) as client:
            url, (first, *others) = vendor.models_url(base_url), vendor.ways_to_list(key)
            response = client.get(url, headers=first)
            for headers in others:
                if not _refused(vendor, response):
                    break
                response = client.get(url, headers=headers)
    except Exception as exc:
        return connection_failure(exc)
    if is_page(response.content) and response.status_code < 500:
        return UpstreamFailure("upstream_error", response.status_code, page=True, no_list=True)
    if response.status_code == 404 or (response.status_code < 300 and not _names_any(vendor, response)):
        return UpstreamFailure("model_not_found", response.status_code, no_list=True)
    if response.status_code < 300:
        return None
    return vendor.failure(response.status_code, response.headers, response.content)


def _refused(vendor: Upstream, response: httpx2.Response) -> bool:
    if response.status_code < 300:
        return False
    return vendor.failure(response.status_code, response.headers, response.content).kind == "unauthorized"


def _names_any(vendor: Upstream, response: httpx2.Response) -> bool:
    try:
        data = response.json()
    except (ValueError, RecursionError):
        return False
    return bool(vendor.read_models(data) or vendor.read_others(data))
