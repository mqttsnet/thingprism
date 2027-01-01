"""Skills: folders with a ``SKILL.md``, one copy of each, linked into the folders of the tools.

A tool has a skill when its folder holds one by that name. What we install lives in our own folder
(``Places.skills``) and the tools get links, so every tool and every account sees the same files.
CC Switch works the same way with a folder of its own; a link into that folder is how we tell that a
skill belongs to it. Such a skill is only linked and unlinked here, never changed or deleted.

A folder that is not a link is the tool's own copy. Switching it off moves it to our folder instead
of deleting it.
"""

import contextlib
import hashlib
import os
import re
import shutil
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from thingprism.integrations.providers.common.links import is_link, make_link, remove_link

from .base import ToolFiles
from .cc_switch import ID as CC_SWITCH
from .editing import EditFailed
from .places import Places

MANIFEST = "SKILL.md"
MAX_FILES = 2000
MAX_BYTES = 50 * 1024 * 1024
MAX_MANIFEST = 512 * 1024
SCRIPTS = frozenset(
    [
        ".sh",
        ".bash",
        ".zsh",
        ".py",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".rb",
        ".pl",
        ".ps1",
        ".bat",
        ".cmd",
        ".php",
        ".lua",
        ".go",
        ".rs",
    ]
)
LEFT_OUT = frozenset([".git", "node_modules", "__pycache__"])
"""Folders that are no part of a skill: programs make them."""
NAME = re.compile(r"[\w.-]{1,100}")


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundSkill:
    name: str
    """Of the folder, which is also what the tools go by."""
    provider: str
    enabled: bool
    title: str = ""
    description: str = ""
    version: str = ""
    source: str = "own"
    """``own``, ``cc_switch``, ``shared`` (``~/.agents/skills``) or the tool it was found in. Empty: in
    the folder of another tool, which says more about it."""
    fixed: bool = False
    """On through a folder shared by all tools: cannot be switched off for this tool alone."""
    linked: bool = False
    files: tuple[str, ...] = ()
    script_files: tuple[str, ...] = ()
    digest: str = ""

    @property
    def managed_by(self) -> str | None:
        return CC_SWITCH if self.source == CC_SWITCH else None


def scan(places: Places, provider: str, files: ToolFiles) -> list[FoundSkill]:
    """The skills one tool has now. One that was never used here has none, although it would read the
    folders that belong to all of them."""
    found: dict[str, FoundSkill] = {}
    if files.skills is None or not (places.home / files.home).is_dir():
        return []
    for folder in folders(places.home / files.skills):
        source, linked = _source(places, provider, folder)
        found[folder.name] = _describe(folder, provider, source=source, linked=linked)
    for shared in files.shared_skills:
        for folder in folders(places.home / shared):
            source, linked = _source(places, "", folder)
            if not source and _inside(folder, places.shared_skills):
                source = "shared"
            if folder.name not in found:
                found[folder.name] = _describe(folder, provider, source=source, linked=linked, fixed=True)
    return list(found.values())


def stored(places: Places) -> list[FoundSkill]:
    """The skills that can be switched on for any tool, whoever uses them now."""
    found: dict[str, FoundSkill] = {}
    for source, place in (
        ("own", places.skills),
        (CC_SWITCH, places.cc_switch_skills),
        ("shared", places.shared_skills),
    ):
        for folder in folders(place):
            found.setdefault(folder.name, _describe(folder, "", source=source))
    return list(found.values())


def share(places: Places, all_files: Iterable[ToolFiles], name: str) -> None:
    """Make a skill that only one tool has available to the others: its folder moves to ours, and the
    tool gets a link in its place. Does nothing for one that can be linked to already."""
    if any((source / MANIFEST).is_file() for source in _sources(places, name)):
        return
    for files in all_files:
        folder = places.home / (files.skills or "") / name
        if files.skills and not is_link(folder) and (folder / MANIFEST).is_file():
            _keep(places, folder)
            switch_on(places, files, name)
            return


def switch_on(places: Places, files: ToolFiles, name: str) -> None:
    target = _target(places, files, name)
    source = next((s for s in _sources(places, name) if (s / MANIFEST).is_file()), None)
    if source is None:
        if (target / MANIFEST).is_file():
            return  # it is the tool's own copy
        raise EditFailed("toolkit_not_found")
    if is_link(target):
        if _resolved(target) == _resolved(source):
            return
        remove_link(target)  # a link that leads nowhere or to an older place
    elif target.exists():
        if digest(target) == digest(source):
            return
        raise EditFailed("toolkit_name_taken")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not files.copies_skills:
            with contextlib.suppress(OSError):
                make_link(source, target, folder=True)
                return
        _copy(source, target)
    except OSError:
        raise EditFailed("toolkit_file_not_written") from None


def renew_copy(places: Places, files: ToolFiles, name: str, before: str) -> None:
    """Bring a tool's copy of one of our skills up to date. ``before``: the fingerprint of ours until now. A
    copy that somebody has changed is kept as a backup."""
    try:
        target = _target(places, files, name)
        if digest(target) == before:
            shutil.rmtree(target)
        else:
            _back_up(places, target)
        _copy(places.skills / name, target)
    except OSError:
        raise EditFailed("toolkit_file_not_written") from None


def switch_off(places: Places, files: ToolFiles, name: str) -> None:
    target = _target(places, files, name)
    if is_link(target):
        remove_link(target)
        return
    if not target.exists():
        if any((places.home / shared / name).exists() for shared in files.shared_skills):
            raise EditFailed("toolkit_shared_skill")
        return
    content = digest(target)
    if any(s.is_dir() and digest(s) == content for s in _sources(places, name)):
        shutil.rmtree(target)  # a copy of what we or CC Switch keep anyway
        return
    _keep(places, target)


def install(places: Places, name: str, content: Mapping[str, bytes]) -> Path | None:
    """Put a skill's files into our folder, replacing an older version, which is kept as a backup: where."""
    if not NAME.fullmatch(name) or name.startswith("."):
        raise EditFailed("toolkit_bad_name")
    if MANIFEST not in content:
        raise EditFailed("toolkit_skill_unreadable")
    if len(content) > MAX_FILES or sum(map(len, content.values())) > MAX_BYTES:
        raise EditFailed("toolkit_skill_too_big")
    fresh = places.skills / f".{name}.new"
    try:
        shutil.rmtree(fresh, ignore_errors=True)
        for path, data in content.items():
            parts = PurePosixPath(path)
            if parts.is_absolute() or ".." in parts.parts or "\\" in path or ":" in path or not parts.parts:
                raise EditFailed("toolkit_unsafe_package")
            place = fresh / parts
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(data)
        final = places.skills / name
        kept = _back_up(places, final) if final.exists() else None
        os.replace(fresh, final)
        return kept
    except OSError:
        raise EditFailed("toolkit_file_not_written") from None
    finally:
        shutil.rmtree(fresh, ignore_errors=True)


def remove(places: Places, all_files: list[ToolFiles], name: str) -> None:
    """Take a skill of ours away from every tool. The files stay in the backups."""
    own = places.skills / name
    for files in all_files:
        target = places.home / (files.skills or "") / name
        if files.skills is None:
            continue
        if is_link(target):
            if _inside(target, places.skills):
                remove_link(target)
        elif target.is_dir() and own.is_dir() and digest(target) == digest(own):
            shutil.rmtree(target)
    if own.is_dir():
        _back_up(places, own)


# ------------------------------------------------------------------ reading a skill


def folders(folder: Path) -> Iterator[Path]:
    """The skills in a folder. Names with a dot in front belong to the tool itself."""
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.name.startswith(".") and (entry / MANIFEST).is_file():
            yield entry


def _describe(
    folder: Path, provider: str, *, source: str, linked: bool = False, fixed: bool = False
) -> FoundSkill:
    head = front_matter(_manifest(folder))
    names = [name for name, _ in _files(folder)]
    return FoundSkill(
        name=folder.name,
        provider=provider,
        enabled=bool(provider),
        title=head.get("name", "")[:120],
        description=head.get("description", "")[:500],
        version=head.get("version", "")[:80],
        source=source,
        fixed=fixed,
        linked=linked,
        files=tuple(names),
        script_files=tuple(name for name in names if is_script(name, folder)),
        digest=digest(folder),
    )


def _manifest(folder: Path) -> str:
    try:
        with (folder / MANIFEST).open("rb") as file:
            return file.read(MAX_MANIFEST).decode("utf-8-sig", "replace")
    except OSError:
        return ""


def local_folder(places: Places, text: str) -> Path:
    """A folder on this computer as a user writes it, with ``~`` for the home directory."""
    folder = places.home / text.strip()[2:] if text.strip().startswith("~/") else Path(text.strip())
    if folder.name == MANIFEST:
        folder = folder.parent
    if not folder.is_absolute() or not (folder / MANIFEST).is_file():
        raise EditFailed("toolkit_no_skill")
    return folder


def about(folder: Path) -> dict[str, object]:
    """A skill with its text, for a page that shows it."""
    found = _describe(folder, "", source="own")
    return {
        "name": found.name,
        "title": found.title,
        "description": found.description,
        "version": found.version,
        "files": list(found.files)[:200],
        "script_files": list(found.script_files)[:200],
        "digest": found.digest,
        "text": _manifest(folder)[:100_000],
    }


def front_matter(text: str) -> dict[str, str]:
    """The simple ``name: value`` lines at the top, with folded values joined. Nothing else of YAML is
    needed, and a skill comes from strangers."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    found: dict[str, str] = {}
    key = ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if match:
            key, value = match[1].lower(), match[2].strip()
            found[key] = "" if value in ("|", ">", "|-", ">-") else value.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            stripped = line.strip()
            if re.match(r"^[\w-]+:\s", stripped) and not found[key]:
                name, _, value = stripped.partition(":")  # ``metadata:`` with ``version:`` below it
                found.setdefault(name.lower(), value.strip().strip("\"'"))
            else:
                found[key] = f"{found[key]} {stripped}".strip()
    return found


def is_script(name: str, folder: Path | None = None) -> bool:
    """Something that can run: by its ending, or because it is marked as a program."""
    if PurePosixPath(name).suffix.lower() in SCRIPTS:
        return True
    return folder is not None and "." not in PurePosixPath(name).name and os.access(folder / name, os.X_OK)


def _files(folder: Path) -> Iterator[tuple[str, Path]]:
    """Every file with its path in the skill. Links inside a skill are not followed."""
    count = 0
    for base, folders, names in os.walk(folder.resolve()):
        folders[:] = sorted(f for f in folders if f not in LEFT_OUT)
        for name in sorted(names):
            path = Path(base) / name
            count += 1
            if count > MAX_FILES:
                return
            if name != ".DS_Store" and not path.is_symlink():
                yield path.relative_to(folder.resolve()).as_posix(), path


def digest(folder: Path) -> str:
    """A fingerprint of a skill's content."""
    out = hashlib.sha256()
    size = 0
    for name, path in _files(folder):
        try:
            size += path.stat().st_size
            data = path.read_bytes() if size <= MAX_BYTES else b""
        except OSError:
            continue
        out.update(f"{name}\0{len(data)}\0".encode())
        out.update(data)
    return out.hexdigest()


def fingerprints(content: Mapping[str, bytes]) -> dict[str, str]:
    """One for each file of a skill, to see later what somebody has changed."""
    return {name: _fingerprint(data) for name, data in content.items() if _counts(name)}


def changed(
    places: Places, all_files: Iterable[ToolFiles], name: str, installed: Mapping[str, str]
) -> list[str]:
    """The files of one of our skills that are not as they were installed: changed, added or deleted. Also in
    the copies that some tools have instead of a link."""
    if not NAME.fullmatch(name) or name.startswith("."):
        raise EditFailed("toolkit_bad_name")
    wanted = {path: mark for path, mark in installed.items() if _counts(path)}

    def mark(path: str, file: Path) -> str:
        """Only what can be as it was installed is read: a skill may have got a model of some gigabytes."""
        same = path in wanted and file.stat().st_size <= MAX_BYTES
        return _fingerprint(file.read_bytes()) if same else ""

    copies = [
        places.home / files.skills / name for files in all_files if files.skills and files.copies_skills
    ]
    found: set[str] = set()
    for folder in (places.skills / name, *copies):
        if is_link(folder) or not folder.is_dir():
            continue
        now = {path: mark(path, file) for path, file in _files(folder) if _counts(path)}
        found |= {path for path in now.keys() | wanted.keys() if now.get(path) != wanted.get(path)}
    return sorted(found)


def _fingerprint(data: bytes) -> str:
    """Line ends of Windows make no other text: editors and Git write them without being asked."""
    text = data if b"\0" in data else data.replace(b"\r\n", b"\n")
    return hashlib.sha256(text).hexdigest()[:32]


def _counts(name: str) -> bool:
    return not LEFT_OUT.intersection(PurePosixPath(name).parts) and PurePosixPath(name).name != ".DS_Store"


def read_files(folder: Path) -> dict[str, bytes]:
    """The whole skill, to take it to another computer."""
    found: dict[str, bytes] = {}
    size = 0
    for name, path in _files(folder):
        found[name] = path.read_bytes()
        size += len(found[name])
        if size > MAX_BYTES:
            raise EditFailed("toolkit_skill_too_big")
    return found


# ------------------------------------------------------------------ places and links


def _sources(places: Places, name: str) -> tuple[Path, ...]:
    """Where a skill may be that several tools can link to."""
    return places.skills / name, places.cc_switch_skills / name, places.shared_skills / name


def _source(places: Places, provider: str, folder: Path) -> tuple[str, bool]:
    """Who a skill in a tool's folder belongs to, and whether it is a link."""
    linked = is_link(folder)
    if linked and _inside(folder, places.skills):
        return "own", True
    if linked and _inside(folder, places.cc_switch_skills):
        return CC_SWITCH, True
    if linked and _inside(folder, places.shared_skills):
        return "shared", True
    if not linked:  # some tools do not follow links, so both programs copy for them
        content = digest(folder)
        for source, kept in zip(("own", CC_SWITCH, "shared"), _sources(places, folder.name), strict=True):
            if kept.is_dir() and digest(kept) == content:
                return source, False
    return provider, linked


def _resolved(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _inside(path: Path, folder: Path) -> bool:
    return _resolved(path).is_relative_to(_resolved(folder))


def _target(places: Places, files: ToolFiles, name: str) -> Path:
    if files.skills is None:
        raise EditFailed("toolkit_not_supported")
    if not NAME.fullmatch(name) or name.startswith("."):
        raise EditFailed("toolkit_bad_name")
    if not (places.home / files.home).is_dir():
        raise EditFailed("toolkit_tool_missing")
    return places.home / files.skills / name


def _copy(source: Path, target: Path) -> None:
    fresh = target.with_name(f".{target.name}.new")
    shutil.rmtree(fresh, ignore_errors=True)
    shutil.copytree(source, fresh, symlinks=True, ignore=shutil.ignore_patterns(".git", "node_modules"))
    os.replace(fresh, target)


def _keep(places: Places, folder: Path) -> None:
    """Move a tool's own skill to our folder."""
    kept = places.skills / folder.name
    try:
        places.skills.mkdir(parents=True, exist_ok=True)
        if kept.exists():
            _back_up(places, kept)
        shutil.move(folder, kept)
    except OSError:
        raise EditFailed("toolkit_file_not_written") from None


def _back_up(places: Places, folder: Path) -> Path:
    backups = places.backups / "skills"
    backups.mkdir(parents=True, exist_ok=True, mode=0o700)
    number = 1
    while (place := backups / f"{folder.name}.{number}").exists():
        number += 1
    shutil.move(folder, place)
    return place
