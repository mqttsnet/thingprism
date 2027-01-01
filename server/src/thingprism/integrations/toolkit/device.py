"""The toolkit as two commands for a user's computer. JSON in, JSON out.

``scan`` looks at every tool and changes nothing. ``apply`` makes changes, one after the other; one
that fails is reported and does not stop the others. Both answer with what the files say afterwards,
because the files decide and other programs change them as well.

Secret values (keys in headers and variables) stay on the computer: a scan names them and leaves the
values out, and a server that is switched on for another tool is copied there from the file that has
it. Only ``with_secrets`` sends them, for the user's own computer, where they never leave it.
"""

import base64
from collections.abc import Container, Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol

from thingprism.core.redact import redact

from . import mcp, mcp_paste, rules, skills
from .base import ToolFiles
from .cc_switch import ID as CC_SWITCH
from .cc_switch import managed_servers
from .editing import EditFailed
from .mcp import FoundServer
from .places import Places
from .probe import as_dict, probe
from .reasons import reason
from .servers import Server
from .skills import FoundSkill


class Tool(Protocol):
    """A vendor, as far as this command needs it."""

    @property
    def id(self) -> str: ...

    @property
    def toolkit(self) -> ToolFiles | None: ...


# ------------------------------------------------------------------ looking


def scan(
    home: Path,
    providers: Iterable[Tool],
    payload: Mapping[str, Any],
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Everything the tools have. With ``check``, an MCP server or a pasted text is tried instead;
    ``environ`` is the environment of the user's shell, which such a server needs to find its programs."""
    places, tools = Places(home), _tools(providers)
    if check := payload.get("check"):
        return _check(places, tools, check, environ)
    return _state(places, tools, with_secrets=bool(payload.get("with_secrets")))


def _tools(providers: Iterable[Tool]) -> dict[str, ToolFiles]:
    return {tool.id: tool.toolkit for tool in providers if tool.toolkit is not None}


def _state(places: Places, tools: Mapping[str, ToolFiles], *, with_secrets: bool) -> dict[str, Any]:
    problems: list[dict[str, Any]] = []
    servers: list[FoundServer] = []
    found_skills: list[FoundSkill] = []
    found_rules: list[dict[str, Any]] = []
    for provider, files in tools.items():
        try:
            servers += mcp.scan(places, provider, files)
        except EditFailed as exc:
            problems.append({"provider": provider, "kind": "mcp", "reason": reason(exc.code).model_dump()})
        found_skills += skills.scan(places, provider, files)
        try:
            found_rules += [
                {"id": rule.id, "name": rule.name, "provider": provider, "digest": rule.digest}
                for rule in rules.scan(places, provider, files)
            ]
        except EditFailed as exc:
            problems.append({"provider": provider, "kind": "rule", "reason": reason(exc.code).model_dump()})
    return {
        "tools": [
            {
                "provider": provider,
                "present": (places.home / files.home).is_dir(),
                "supports": list(files.supports),
                "path": f"~/{files.home}",
            }
            for provider, files in tools.items()
        ],
        "sources": _sources(places, tools, servers, found_skills),
        "mcp": _servers(servers, managed_servers(places.home), with_secrets=with_secrets),
        "skills": _skills(found_skills, skills.stored(places)),
        "rules": found_rules,
        "problems": problems,
    }


def _sources(
    places: Places, tools: Mapping[str, ToolFiles], servers: list[FoundServer], found: list[FoundSkill]
) -> list[dict[str, Any]]:
    """The places that are read, and how many things each has."""
    count = dict.fromkeys(tools, 0)
    for item in (*servers, *(skill for skill in found if not skill.fixed)):
        count[item.provider] += 1
    out = [
        {
            "id": provider,
            "path": f"~/{files.home}",
            "present": (places.home / files.home).is_dir(),
            "count": count[provider],
        }
        for provider, files in tools.items()
    ]
    for id, folder in (("cc_switch", places.cc_switch_skills), ("shared", places.shared_skills)):
        out.append(
            {
                "id": id,
                "path": "~/" + folder.relative_to(places.home).as_posix(),
                "present": folder.is_dir(),
                "count": len(list(skills.folders(folder))),
            }
        )
    return out


def _servers(
    found: list[FoundServer], managed: Container[str], *, with_secrets: bool
) -> list[dict[str, Any]]:
    """``variant`` tells the ways apart in which tools have a server of the same name: 0 is the most
    common one. Compared here, since the secret values are part of the comparison."""
    out = []
    for item in found:
        variants = _variants([other.server for other in found if other.name == item.name])
        entry = {
            "name": item.name,
            "provider": item.provider,
            "enabled": item.enabled,
            "server": item.server.without_secrets(),
            "managed_by": CC_SWITCH if item.name in managed else None,
            "digest": item.server.digest,
            "tools_off": list(item.tools_off) if item.tools_off is not None else None,
            "variant": next(i for i, server in enumerate(variants) if server.same_as(item.server)),
        }
        if with_secrets:
            entry["complete"] = item.server.as_dict()
        out.append(entry)
    return out


def _variants(servers: list[Server]) -> list[Server]:
    """Those that differ, the most common first."""
    counted: list[tuple[int, Server]] = []
    for server in servers:
        if not any(server.same_as(known) for _, known in counted):
            counted.append((sum(server.same_as(other) for other in servers), server))
    return [server for _, server in sorted(counted, key=lambda entry: -entry[0])]


def _skills(found: list[FoundSkill], stored: list[FoundSkill]) -> list[dict[str, Any]]:
    names = {skill.name for skill in found}
    # A skill nobody has switched on is listed without a tool.
    everything = found + [skill for skill in stored if skill.name not in names]
    owners = {skill.name: skill.source for skill in reversed(everything) if skill.source}
    return [
        {
            "name": skill.name,
            "provider": skill.provider or None,
            "enabled": skill.enabled,
            "fixed": skill.fixed,
            "title": skill.title,
            "description": skill.description,
            "version": skill.version,
            "source": skill.source or owners.get(skill.name, "shared"),
            "managed_by": skill.managed_by,
            "files": list(skill.files)[:200],
            "script_files": list(skill.script_files)[:200],
            "digest": skill.digest,
        }
        for skill in everything
    ]


# ------------------------------------------------------------------ trying


def _check(
    places: Places,
    tools: Mapping[str, ToolFiles],
    check: Mapping[str, Any],
    environ: Mapping[str, str] | None,
) -> dict[str, Any]:
    """``{"text"}`` (pasted), ``{"server"}`` (complete) or ``{"name", "provider"?}`` (installed). Answers
    each server with what it can do.
    ``{"folder"}`` describes the skill in a folder of the computer, ``{"skill": name}`` an installed one. With
    ``{"installed": fingerprints}`` as well it answers which of its files somebody has changed since."""
    try:
        if check.get("folder"):
            return {"reason": None, "skill": skills.about(skills.local_folder(places, check["folder"]))}
        if check.get("skill") and check.get("installed"):
            wrong = skills.changed(places, tools.values(), check["skill"], check["installed"])
            return {"reason": None, "changed": wrong}
        if check.get("skill"):
            return {"reason": None, "skill": skills.about(_skill_folder(places, tools, check["skill"]))}
        if check.get("text"):
            readers = [files.mcp.entry.read for files in tools.values() if files.mcp]
            servers = [(item.name, item.server) for item in mcp_paste.read_paste(check["text"], readers)]
        elif check.get("server"):
            servers = [(str(check.get("name") or ""), Server.from_dict(check["server"]))]
        else:
            servers = [(check["name"], _known_server(places, tools, check["name"], check.get("provider")))]
    except EditFailed as exc:
        return {"reason": reason(exc.code).model_dump(), "found": []}
    found = []
    for name, server in servers[:20]:
        result = as_dict(probe(server, environ=environ))
        problem, params = result.pop("problem"), result.pop("params")
        result["output"] = [redact(line) for line in result["output"]][-20:]
        entry = {
            "name": name,
            "server": server.without_secrets(),
            "reason": reason(problem, **params).model_dump() if problem else None,
            **result,
        }
        if check.get("text"):
            entry["complete"] = server.as_dict()  # the user has just typed it
        found.append(entry)
    return {"reason": None, "found": found}


def _skill_folder(places: Places, tools: Mapping[str, ToolFiles], name: str) -> Path:
    if not skills.NAME.fullmatch(name) or name.startswith("."):
        raise EditFailed("toolkit_bad_name")
    read = [places.home / files.skills for files in tools.values() if files.skills]
    for folder in (places.skills, places.cc_switch_skills, *read, places.shared_skills):
        if (folder / name / skills.MANIFEST).is_file():
            return folder / name
    raise EditFailed("toolkit_not_found")


def _known_server(places: Places, tools: Mapping[str, ToolFiles], name: str, provider: str | None) -> Server:
    """A server as one of the tools has it: the given tool, else one where it is switched on."""
    found: list[FoundServer] = []
    for id, files in tools.items():
        try:
            found += [item for item in mcp.scan(places, id, files) if item.name == name]
        except EditFailed:
            continue  # its file is broken; another tool may have it as well
    if not found:
        raise EditFailed("toolkit_not_found")
    found.sort(key=lambda item: (item.provider != provider, not item.enabled))
    return found[0].server.plain()


# ------------------------------------------------------------------ changing


def apply(
    home: Path,
    providers: Iterable[Tool],
    payload: Mapping[str, Any],
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """``changes`` is a list of::

    {"op": "switch", "kind": "mcp"|"skill", "name", "provider", "enabled", "server"?: complete}
    {"op": "unify", "name", "from": provider}            every tool gets the server as that one has it
    {"op": "tools", "name", "off": [names]}              single tools of a server, where that is possible
    {"op": "install", "name", "files": {path: base64}}   a skill into our folder
    {"op": "install", "name", "folder"}                  the same from a folder on the computer
    {"op": "rule", "id", "name", "text", "provider", "enabled"}
    {"op": "remove", "kind", "name" or "id"}             from every tool
    """
    places, tools = Places(home), _tools(providers)
    results = []
    for change in payload.get("changes") or []:
        try:
            backup = _one(places, tools, change)
            kept = {"backup": str(backup)} if backup else {}
            results.append({"ok": True, "reason": None, **kept})
        except EditFailed as exc:
            results.append({"ok": False, "reason": reason(exc.code).model_dump()})
    state = _state(places, tools, with_secrets=bool(payload.get("with_secrets")))
    return {"results": results, "state": state}


def _one(places: Places, tools: Mapping[str, ToolFiles], change: Mapping[str, Any]) -> Path | None:
    """Where the earlier files are now, for what was replaced as a whole."""
    match change.get("op"), change.get("kind"):
        case "switch", "mcp":
            _switch_server(places, tools, change)
        case "switch", "skill":
            files = _files(tools, change["provider"])
            if change["enabled"]:
                skills.share(places, tools.values(), change["name"])
                skills.switch_on(places, files, change["name"])
            else:
                skills.switch_off(places, files, change["name"])
        case "unify", _:
            _unify(places, tools, change["name"], change["from"])
        case "tools", _:
            for provider, files in tools.items():
                mcp.switch_tools(places, provider, files, change["name"], change["off"])
        case "install", _:
            return _install(places, tools, change)
        case "rule", _:
            files = _files(tools, change["provider"])
            if change["enabled"]:
                rules.write(places, files, change["id"], change["name"], change["text"])
            else:
                rules.remove(places, files, change["id"])
        case "remove", "mcp":
            for provider, files in tools.items():
                mcp.remove(places, provider, files, change["name"])
        case "remove", "skill":
            skills.remove(places, list(tools.values()), change["name"])
        case "remove", "rule":
            for files in tools.values():
                rules.remove(places, files, change["id"])
        case _:
            raise EditFailed("toolkit_not_supported")
    return None


def _switch_server(places: Places, tools: Mapping[str, ToolFiles], change: Mapping[str, Any]) -> None:
    provider, name = change["provider"], change["name"]
    files = _files(tools, provider)
    if not change["enabled"]:
        mcp.switch_off(places, provider, files, name)
        return
    wanted = Server.from_dict(change["server"]) if change.get("server") else None
    if wanted is None and not any(item.name == name for item in mcp.scan(places, provider, files)):
        wanted = _known_server(places, tools, name, None)
    mcp.switch_on(places, provider, files, name, wanted)


def _unify(places: Places, tools: Mapping[str, ToolFiles], name: str, model: str) -> None:
    server = _known_server(places, tools, name, model)
    for provider, files in tools.items():
        item = next((item for item in mcp.scan(places, provider, files) if item.name == name), None)
        if item is not None and item.enabled and not item.server.same_as(server):
            mcp.switch_on(places, provider, files, name, server)


def _install(places: Places, tools: Mapping[str, ToolFiles], change: Mapping[str, Any]) -> Path | None:
    name = change["name"]
    if change.get("folder"):
        content = skills.read_files(skills.local_folder(places, change["folder"]))
    else:
        content = {path: base64.b64decode(data) for path, data in change["files"].items()}
    before = skills.digest(places.skills / name)
    backup = skills.install(places, name, content)
    for files in tools.values():
        if files.skills and files.copies_skills and (places.home / files.skills / name).is_dir():
            skills.renew_copy(places, files, name, before)
    return backup


def _files(tools: Mapping[str, ToolFiles], provider: str) -> ToolFiles:
    files = tools.get(provider)
    if files is None:
        raise EditFailed("toolkit_not_supported")
    return files
