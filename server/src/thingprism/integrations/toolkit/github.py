"""Skills from GitHub: finding them in a repository, taking one, and looking for a newer version.

Only GitHub's own addresses are asked; what the user gives is the name of a repository and a folder.
A repository is taken as an archive in memory and nothing of it is run.
"""

import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx2

from .editing import EditFailed
from .skills import MANIFEST, MAX_BYTES, MAX_FILES, front_matter

API = "https://api.github.com"
ARCHIVE = "https://codeload.github.com"
MAX_ARCHIVE = 100 * 1024 * 1024
TIMEOUT = httpx2.Timeout(30.0, connect=10.0)
USER_AGENT = "ThingPrism"

_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")


@dataclass(frozen=True, slots=True)
class Place:
    """A folder in a repository. ``ref``: branch, tag or commit; empty: the default branch."""

    repo: str
    """``owner/name``."""
    path: str = ""
    ref: str = ""


@dataclass(frozen=True, slots=True)
class RepoSkill:
    name: str
    description: str
    version: str
    path: str


def read_address(text: str) -> Place | None:
    """``https://github.com/owner/name/tree/main/skills/review``, or ``owner/name/skills/review``."""
    text = text.strip().removesuffix("/")
    if "://" in text:
        parts = urlsplit(text)
        if parts.hostname not in ("github.com", "www.github.com"):
            return None
        words = [unquote(word) for word in parts.path.split("/") if word]
    else:
        words = text.split("/")
    if len(words) < 2 or not all(_NAME.fullmatch(word) for word in words[:2]):
        return None
    repo = f"{words[0]}/{words[1].removesuffix('.git')}"
    rest = words[2:]
    ref = ""
    if rest and rest[0] in ("tree", "blob") and "://" in text:
        ref, rest = rest[1] if len(rest) > 1 else "", rest[2:]
    if rest and rest[-1] == MANIFEST:
        rest = rest[:-1]
    if any(word in ("", ".", "..") or "\\" in word for word in rest):
        return None
    return Place(repo, "/".join(rest), ref)


class Repository:
    """One repository at one commit, in memory."""

    def __init__(self, place: Place, commit: str, archive: zipfile.ZipFile) -> None:
        self.place = place
        self.commit = commit
        self._archive = archive
        self._names = [info for info in archive.infolist() if not info.is_dir()]

    def skills(self) -> list[RepoSkill]:
        """Every folder with a ``SKILL.md`` below the wanted place."""
        found = []
        for info in self._names:
            path = PurePosixPath(*PurePosixPath(info.filename).parts[1:])  # without the archive's own folder
            if path.name != MANIFEST or info.file_size > 1024 * 1024:
                continue
            folder = "" if str(path.parent) == "." else str(path.parent)
            if self.place.path and folder != self.place.path and not folder.startswith(self.place.path + "/"):
                continue
            head = front_matter(self._archive.read(info).decode("utf-8-sig", "replace"))
            name = PurePosixPath(folder).name or self.place.repo.split("/")[1]
            found.append(
                RepoSkill(name, head.get("description", "")[:500], head.get("version", "")[:80], folder)
            )
        exact = [skill for skill in found if skill.path == self.place.path]
        return exact or sorted(found, key=lambda skill: skill.path)

    def files(self, folder: str) -> dict[str, bytes]:
        """The files of one skill. Links in the archive are left out."""
        out: dict[str, bytes] = {}
        size = 0
        prefix = f"{folder}/" if folder else ""
        for info in self._names:
            path = "/".join(PurePosixPath(info.filename).parts[1:])
            is_link = (info.external_attr >> 16) & 0o170000 == 0o120000
            if not path.startswith(prefix) or is_link:
                continue
            size += info.file_size
            if size > MAX_BYTES or len(out) >= MAX_FILES:
                raise EditFailed("toolkit_skill_too_big")
            out[path.removeprefix(prefix)] = self._archive.read(info)
        return out


def take(place: Place, *, transport: httpx2.BaseTransport | None = None) -> Repository:
    """Raises ``EditFailed``."""
    with _client(transport) as client:
        commit = _commit(client, place)
        address = f"{ARCHIVE}/{place.repo}/zip/{commit}"
        data = io.BytesIO()
        try:
            with client.stream("GET", address) as response:
                if response.status_code != 200:
                    raise EditFailed("toolkit_repo_unreachable")
                for chunk in response.iter_bytes():
                    data.write(chunk)
                    if data.tell() > MAX_ARCHIVE:
                        raise EditFailed("toolkit_skill_too_big")
            return Repository(place, commit, zipfile.ZipFile(data))
        except (httpx2.HTTPError, zipfile.BadZipFile):
            raise EditFailed("toolkit_repo_unreachable") from None


def latest(place: Place, *, transport: httpx2.BaseTransport | None = None) -> str:
    """The commit that last changed the folder. Raises ``EditFailed``."""
    with _client(transport) as client:
        return _commit(client, place)


def _commit(client: httpx2.Client, place: Place) -> str:
    params = {"per_page": "1"}
    if place.path:
        params["path"] = place.path
    if place.ref:
        params["sha"] = place.ref
    try:
        response = client.get(f"{API}/repos/{quote(place.repo)}/commits", params=params)
        data: Any = response.json() if response.status_code == 200 else None
    except (httpx2.HTTPError, ValueError):
        raise EditFailed("toolkit_repo_unreachable") from None
    if response.status_code in (403, 429):
        raise EditFailed("toolkit_repo_limit")
    if response.status_code in (404, 409, 422) or data == []:
        raise EditFailed("toolkit_repo_not_found")
    commit = data[0].get("sha") if isinstance(data, list) and isinstance(data[0], dict) else None
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise EditFailed("toolkit_repo_unreachable")
    return commit


def _client(transport: httpx2.BaseTransport | None) -> httpx2.Client:
    return httpx2.Client(
        transport=transport,
        timeout=TIMEOUT,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
        follow_redirects=False,
    )
