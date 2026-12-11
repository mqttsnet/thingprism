"""ThingPrism's own releases, read from the GitHub releases API to tell administrators about updates.

Only the release list is requested. Nothing about the installation is sent beyond the request itself
(the User-Agent names the ThingPrism version, as GitHub asks every client to identify itself).
"""

import re
from dataclasses import dataclass
from datetime import datetime

import httpx2

TIMEOUT = httpx2.Timeout(10.0)
NOTES_LIMIT = 20_000
"""Release notes longer than this are cut; the release page has the rest."""

_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


class ReleaseError(Exception):
    def __init__(self, code: str, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail[:300]


@dataclass(frozen=True, slots=True)
class Asset:
    name: str
    url: str
    size: int


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    """Without the ``v`` of the tag, e.g. ``0.0.5`` or ``1.0.0-rc.1``."""
    name: str
    notes: str
    url: str
    published_at: datetime | None
    prerelease: bool
    assets: tuple[Asset, ...]


VersionKey = tuple[int, int, int, int, tuple[tuple[int, int | str], ...]]


def version_key(text: str) -> VersionKey | None:
    """A sort key that orders versions the way semantic versioning does: ``1.0.0-rc.2`` <
    ``1.0.0-rc.10`` < ``1.0.0``. None for anything that is not ``X.Y.Z[-pre][+build]``."""
    match = _VERSION.match(text.strip())
    if not match:
        return None
    major, minor, patch, pre = match.groups()
    if pre is None:
        return int(major), int(minor), int(patch), 1, ()
    parts = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split("."))
    return int(major), int(minor), int(patch), 0, parts


def is_newer(candidate: str, current: str) -> bool:
    new, old = version_key(candidate), version_key(current)
    return new is not None and old is not None and new > old


def newest(releases: list[Release], *, prerelease: bool) -> Release | None:
    """The highest version among the releases, previews included only when asked."""
    eligible = [r for r in releases if prerelease or not r.prerelease]
    return max(eligible, key=lambda r: version_key(r.version) or (0, 0, 0, 0, ()), default=None)


def list_releases(
    url: str, *, user_agent: str, transport: httpx2.BaseTransport | None = None
) -> list[Release]:
    """Published releases, newest first as GitHub lists them. Drafts and tags that are not a
    version are left out."""
    try:
        with httpx2.Client(timeout=TIMEOUT, transport=transport, follow_redirects=True) as client:
            response = client.get(
                url,
                params={"per_page": 30},
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": user_agent,
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
    except httpx2.TimeoutException:
        raise ReleaseError("timeout", "连接 GitHub 超时，请稍后重试") from None
    except httpx2.TransportError as exc:
        raise ReleaseError(
            "unreachable", "无法连接 GitHub，请检查服务器能否访问 api.github.com", str(exc)
        ) from None
    if response.status_code in (403, 429):
        raise ReleaseError("rate_limited", "GitHub 暂时限制了查询次数，请过一小时再试", response.text)
    if response.status_code >= 400:
        raise ReleaseError("unavailable", f"GitHub 返回了错误（{response.status_code}），请稍后重试")
    try:
        rows = response.json()
    except ValueError:
        raise ReleaseError("bad_response", "GitHub 返回的数据无法识别", response.text) from None
    if not isinstance(rows, list):
        raise ReleaseError("bad_response", "GitHub 返回的数据无法识别")
    return [release for row in rows if (release := _release(row)) is not None]


def _release(row: object) -> Release | None:
    if not isinstance(row, dict) or row.get("draft"):
        return None
    tag = row.get("tag_name")
    if not isinstance(tag, str) or version_key(tag) is None:
        return None
    version = tag.strip().removeprefix("v")
    body = row.get("body")
    notes = body if isinstance(body, str) else ""
    if len(notes) > NOTES_LIMIT:
        notes = notes[:NOTES_LIMIT].rstrip() + "\n\n…"
    assets = tuple(
        Asset(name=a["name"], url=a["browser_download_url"], size=int(a.get("size") or 0))
        for a in row.get("assets") or []
        if isinstance(a, dict)
        and isinstance(a.get("name"), str)
        and isinstance(a.get("browser_download_url"), str)
        and a["browser_download_url"].startswith("https://")
    )
    url = row.get("html_url")
    name = row.get("name")
    return Release(
        version=version,
        name=name.strip()[:200] if isinstance(name, str) else "",
        notes=notes,
        url=url if isinstance(url, str) and url.startswith(("https://", "http://")) else "",
        published_at=_time(row.get("published_at")),
        prerelease=bool(row.get("prerelease")),
        assets=assets,
    )


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
