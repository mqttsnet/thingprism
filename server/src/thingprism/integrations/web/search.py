"""Web search providers. The search terms leave the server; nothing is scraped from platforms.

Providers are configured per workspace by an administrator:

- ``searxng``: a SearXNG instance (self-hosted or trusted), JSON API at ``<base>/search``.
- ``brave``: Brave Search API, ``https://api.search.brave.com`` with a subscription token.
"""

from dataclasses import dataclass
from html import unescape
from re import sub
from typing import Literal
from urllib.parse import urlsplit

import httpx2

ProviderKind = Literal["searxng", "brave"]
TIMEOUT = httpx2.Timeout(12.0)
BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"


class SearchError(Exception):
    def __init__(self, code: str, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail[:300]


@dataclass(frozen=True, slots=True)
class Result:
    title: str
    url: str
    snippet: str


def search(
    kind: ProviderKind,
    query: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    limit: int = 8,
    transport: httpx2.BaseTransport | None = None,
) -> list[Result]:
    query = " ".join(query.split())[:300]
    try:
        with httpx2.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False) as client:
            if kind == "searxng":
                if not base_url:
                    raise SearchError("not_configured", "搜索服务地址未配置")
                response = client.get(
                    f"{base_url}/search",
                    params={"q": query, "format": "json"},
                    headers={"Accept": "application/json"},
                )
                rows = _json(response).get("results", [])
                pairs = [
                    (r.get("title"), r.get("url"), r.get("content")) for r in rows if isinstance(r, dict)
                ]
            else:
                if not api_key:
                    raise SearchError("not_configured", "搜索服务的 API Key 未填写")
                response = client.get(
                    BRAVE_URL,
                    params={"q": query, "count": min(limit, 20)},
                    headers={"Accept": "application/json", "X-Subscription-Token": api_key},
                )
                rows = (_json(response).get("web") or {}).get("results", [])
                pairs = [
                    (r.get("title"), r.get("url"), r.get("description")) for r in rows if isinstance(r, dict)
                ]
    except httpx2.TimeoutException:
        raise SearchError("timeout", "搜索服务响应超时，请稍后重试") from None
    except httpx2.TransportError as exc:
        raise SearchError("unavailable", "无法连接搜索服务，请稍后重试", str(exc)) from None

    results: list[Result] = []
    seen: set[str] = set()
    for title, url, snippet in pairs:
        if not isinstance(url, str) or url in seen or not _web_url(url):
            continue
        seen.add(url)
        results.append(Result(title=_clean(title)[:300] or url[:300], url=url, snippet=_clean(snippet)[:500]))
        if len(results) >= limit:
            break
    return results


def _json(response: httpx2.Response) -> dict:
    if response.status_code in (401, 403):
        raise SearchError("auth", "搜索服务拒绝了请求，请让管理员检查搜索设置", response.text[:300])
    if response.status_code == 429:
        raise SearchError("rate_limited", "搜索服务限制了请求频率或额度不足，请稍后重试")
    if response.status_code >= 400:
        raise SearchError("unavailable", f"搜索服务返回了错误（{response.status_code}），请稍后重试")
    try:
        data = response.json()
    except ValueError:
        raise SearchError("bad_response", "搜索服务返回的数据无法识别", response.text[:300]) from None
    if not isinstance(data, dict):
        raise SearchError("bad_response", "搜索服务返回的数据无法识别")
    return data


def _web_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.hostname) and len(url) <= 2048


def _clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(unescape(sub(r"<[^>]+>", " ", value)).split())
