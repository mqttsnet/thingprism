"""Skills, MCP servers and rules of a workspace's computers: the list, and every change to it.

A change goes to the computer first and into the list only through its answer, because the tools' files
decide. Items of the workspace itself (``share``) are kept here and are copied to a computer when a
member switches them on there. Adding is in ``adding``, what is sent to a computer in ``applying``.
"""

import logging
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.live_rows import follow
from thingprism.core.schemas import Reason
from thingprism.integrations.toolkit import github, skills
from thingprism.integrations.toolkit.editing import EditFailed
from thingprism.integrations.toolkit.servers import Server
from thingprism.integrations.web import AddressRule
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext

from . import applying, asking, merging, packages, publishing, showing, sign_ins
from .adding import add, check
from .models import ToolkitItem, ToolkitSettings
from .publishing import PublicServer, public_servers
from .reasons import reason
from .schemas import (
    ToolkitColumn,
    ToolkitColumnResult,
    ToolkitFailure,
    ToolkitItemDetail,
    ToolkitItemOut,
    ToolkitItemUpdate,
    ToolkitRenewed,
    ToolkitSignInOut,
    ToolkitSourceIn,
    ToolkitSourceOut,
    ToolkitSwitch,
    ToolkitSynced,
    ToolkitUnify,
)

__all__ = ["PublicServer", "add", "check", "configure", "public_servers"]

log = logging.getLogger("thingprism.toolkit")

ANSWERS_AT_ONCE = 15.0
NAMED = 50
"""So many files are named of what has changed."""


follow(
    ToolkitItem,
    "toolkit",
    permission="toolkit.read",
    device_id=lambda row: row.device_id,
    # The team's own were not given to everybody.
    id=lambda row: row.id if row.device_id is not None else None,
)


def configure(*, box: SecretBox, data_dir: Path, addresses: AddressRule) -> None:
    """Called once when the app is made: servers with keys are sealed, skills of the workspace are kept
    in the data directory."""
    merging.configure(box)
    sign_ins.configure(box=box, addresses=addresses)
    packages.configure(data_dir)


class ItemNotFound(NotFound):
    code = "toolkit_item_not_found"


# ------------------------------------------------------------------ reading


def _has_team(session: Session, ctx: WorkspaceContext) -> bool:
    """Admins always; members when it was given to them."""
    return "toolkit.share" in workspace.permissions_of(ctx) or sharing.has_toolkit(
        session, ctx.workspace_id, ctx.user.id
    )


def get(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> ToolkitItem:
    """An item the member may see: the workspace's, or one of a computer they may use."""
    row = session.get(ToolkitItem, item_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise ItemNotFound("没有找到这一项")
    if row.device_id is None and not _has_team(session, ctx):
        raise ItemNotFound("没有找到这一项")
    if row.device_id is not None:
        asking.device_for(session, ctx, row.device_id)
    return row


def _to_change(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> ToolkitItem:
    """What everybody uses is for admins; what is on a computer, for the person it belongs to. Asked before
    anything is written: some changes are only noted here and never reach the computer."""
    row = get(session, ctx, item_id)
    if row.device_id is None:
        workspace.require(ctx, "toolkit.share")
    else:
        asking.require_own(session, ctx, row.device_id)
    return row


def list_items(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, kind: Any = None
) -> list[ToolkitItemOut]:
    return showing.items(
        session, showing.listed(session, ctx.workspace_id, device_id, kind, team=_has_team(session, ctx))
    )


def read(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> ToolkitItemDetail:
    """With the text of a skill, if its computer answers; without it otherwise."""
    row = get(session, ctx, item_id)
    text: str | None = None
    if row.kind == "skill":
        text = _skill_text(session, ctx, row)
    own = row.device_id is None or asking.is_own(session, ctx, row.device_id)
    return showing.detail(session, row, text, private=not own)


def _skill_text(session: Session, ctx: WorkspaceContext, row: ToolkitItem) -> str | None:
    if row.device_id is None:
        return (
            packages.load(row.package).get("SKILL.md", b"").decode("utf-8", "replace")
            if row.package
            else None
        )
    try:
        payload = {"check": {"skill": row.name}}
        found = asking.ask(session, ctx, row.device_id, "toolkit_scan", payload, seconds=5)
    except AppError:  # it is off, or somebody else's
        return None
    skill = found.get("skill")
    return skill.get("text") if isinstance(skill, dict) else None


def sync(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> ToolkitSynced:
    before = {row.id: _fingerprint(session, row) for row in _on(session, device_id)}
    asking.ask(session, ctx, device_id, "toolkit_scan", {}, seconds=ANSWERS_AT_ONCE)
    after = _on(session, device_id)
    added = [row for row in after if row.id not in before]
    kept = {row.id: _fingerprint(session, row) for row in after if row.id in before}
    changed = sum(before[id] != mark for id, mark in kept.items()) + len(before.keys() - kept.keys())
    return ToolkitSynced(added=showing.items(session, added), changed=changed, synced_at=utcnow())


def _on(session: Session, device_id: uuid.UUID) -> list[ToolkitItem]:
    return list(session.scalars(select(ToolkitItem).where(ToolkitItem.device_id == device_id)))


def _fingerprint(session: Session, row: ToolkitItem) -> tuple[Any, ...]:
    states = showing.states_of(session, [row]).get(row.id, [])
    return row.digest, row.name, tuple(sorted((s.provider, s.enabled, s.differs) for s in states))


# ------------------------------------------------------------------ switching on and off


def switch(
    session: Session,
    ctx: WorkspaceContext,
    item_id: uuid.UUID,
    data: ToolkitSwitch,
    device_id: uuid.UUID | None,
) -> ToolkitItemOut:
    row = get(session, ctx, item_id)
    applying.require_support(data.provider, row.kind)
    if row.device_id is None:
        if not data.enabled:
            return applying.shown(session, row)
        place = asking.device_for(session, ctx, device_id)
        asking.require_own(session, ctx, place)
        row = applying.on_this_computer(session, ctx, row, place)
    applying.switch(session, ctx, row, {data.provider: data.enabled})
    return applying.shown(session, session.get_one(ToolkitItem, row.id))


def switch_column(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: ToolkitColumn
) -> ToolkitColumnResult:
    """Everything of a kind for one tool. What has it through a shared folder stays as it is."""
    applying.require_support(data.provider, data.kind)
    rows = [
        r for r in showing.listed(session, ctx.workspace_id, device_id, data.kind) if r.device_id is not None
    ]
    states = showing.states_of(session, rows)
    due = []
    for row in rows:
        state = next((s for s in states.get(row.id, []) if s.provider == data.provider), None)
        if (state is not None and state.enabled) != data.enabled and not (state is not None and state.fixed):
            due.append(row)
    if not due:
        return ToolkitColumnResult(changed=[], failed=[])
    ids = [row.id for row in due]
    results = applying.apply_each(
        session, ctx, device_id, [applying.change_for(row, data.provider, data.enabled) for row in due]
    )
    failed = [ToolkitFailure(id=id, reason=why) for id, why in zip(ids, results, strict=True) if why]
    bad = {failure.id for failure in failed}
    return ToolkitColumnResult(changed=[id for id in ids if id not in bad], failed=failed)


# ------------------------------------------------------------------ changing and removing


def update(
    session: Session, ctx: WorkspaceContext, item_id: uuid.UUID, data: ToolkitItemUpdate
) -> ToolkitItemOut:
    row = _to_change(session, ctx, item_id)
    sent = data.model_fields_set
    if row.managed_by and sent - {"public", "tools"}:
        raise Conflict.because(reason("toolkit_managed", program=showing.origin(row.managed_by).text))
    if data.public is not None:
        workspace.require(ctx, "toolkit.share")
        if data.public:
            publishing.check(session, ctx, row)
        row.public = data.public
    if "description" in sent and row.kind != "skill":
        row.description = data.description or ""
    if row.kind == "rule" and sent & {"name", "content"}:
        _change_rule(session, ctx, row, data)
    if data.tools is not None and row.kind == "mcp":
        applying.set_tools(session, ctx, row, data.tools)
    row = session.get_one(ToolkitItem, item_id)
    row.updated_at = utcnow()
    applying.audit_change(session, ctx, "toolkit.updated", row, fields=sorted(sent))
    session.flush()
    return applying.shown(session, row)


def _change_rule(session: Session, ctx: WorkspaceContext, row: ToolkitItem, data: ToolkitItemUpdate) -> None:
    if data.name:
        row.name = " ".join(data.name.split())
    if data.content is not None:
        applying.set_text(row, data.content)
    session.flush()
    states = showing.states_of(session, [row]).get(row.id, [])
    applying.switch(session, ctx, row, {s.provider: True for s in states if s.enabled})


def delete(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> None:
    """From every tool of its computer. The files' old content stays in the backups there."""
    row = _to_change(session, ctx, item_id)
    if row.managed_by:
        raise Conflict.because(reason("toolkit_managed", program=showing.origin(row.managed_by).text))
    applying.audit_change(session, ctx, "toolkit.removed", row)
    if row.device_id is not None:
        change = {"op": "remove", "kind": row.kind, "name": row.name, "id": str(row.id)}
        applying.apply(session, ctx, row.device_id, [change], label=row.title or row.name)
    left = session.get(ToolkitItem, item_id)
    if left is not None:
        session.delete(left)
    session.flush()


def unify(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID, data: ToolkitUnify) -> ToolkitItemOut:
    """Every tool gets it in the same form."""
    row = get(session, ctx, item_id)
    states = [s for s in showing.states_of(session, [row]).get(row.id, []) if s.enabled]
    if row.device_id is None or not states:
        return applying.shown(session, row)
    if row.kind == "rule":
        applying.switch(session, ctx, row, {s.provider: True for s in states})
    else:
        same = [s.provider for s in states if not s.differs]
        model = (
            data.provider
            if data.provider in {s.provider for s in states}
            else (same or [states[0].provider])[0]
        )
        change = {"op": "unify", "name": row.name, "from": model}
        applying.apply(session, ctx, row.device_id, [change], label=row.name)
    return applying.shown(session, session.get_one(ToolkitItem, item_id))


def test(
    session: Session, ctx: WorkspaceContext, item_id: uuid.UUID, device_id: uuid.UUID | None
) -> ToolkitItemOut:
    """Start or call an MCP server once and see what it can do."""
    row = get(session, ctx, item_id)
    if row.kind != "mcp":
        return applying.shown(session, row)
    if row.device_id is not None:
        asking.require_own(session, ctx, row.device_id)
    kept = merging.unseal(row)
    server = Server.from_dict(kept) if kept is not None else None
    on, name = row.device_id or device_id, row.name
    found = sign_ins.look(session, item_id, server) if server is not None else None
    if found is None:
        place = asking.device_for(session, ctx, on)
        if server is not None:
            found = applying.probe(session, ctx, place, server)
        else:
            answer = asking.ask(session, ctx, place, "toolkit_scan", {"check": {"name": name}})
            found = (answer.get("found") or [{"reason": answer.get("reason")}])[0]
    row = session.get_one(ToolkitItem, item_id)
    row.status_reason = Reason.model_validate(found["reason"]) if found.get("reason") else None
    row.checked_at = utcnow()
    if row.status_reason is None:
        off = {tool["name"] for tool in row.tools if not tool.get("enabled", True)}
        row.tools = [
            {"name": t["name"], "description": t.get("description") or "", "enabled": t["name"] not in off}
            for t in found.get("tools") or []
        ]
        row.tokens = found.get("tokens")
        row.description = row.description or (found.get("title") or "")[:500]
    session.flush()
    return applying.shown(session, row)


def sign_in(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID, base: str) -> ToolkitSignInOut:
    """Sign ThingPrism in at a server that asks for it. Answers the page to open in the browser."""
    row = _to_sign_in(session, ctx, item_id)
    server = merging.unseal(row)
    session.expunge(row)
    session.commit()  # the server may take its time
    return ToolkitSignInOut(url=sign_ins.begin(row, server, ctx.user.id, base))


def sign_out(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> ToolkitItemOut:
    row = _to_sign_in(session, ctx, item_id)
    applying.audit_change(session, ctx, "toolkit.updated", row, fields=["sign_in"], signed_in=False)
    row.updated_at = utcnow()
    sign_ins.end(session, item_id)
    return applying.shown(session, session.get_one(ToolkitItem, item_id))


def _to_sign_in(session: Session, ctx: WorkspaceContext, item_id: uuid.UUID) -> ToolkitItem:
    row = _to_change(session, ctx, item_id)
    if row.public:
        workspace.require(ctx, "toolkit.share")
    return row


def came_back(factory: sessionmaker[Session], query: dict[str, str]) -> Reason | None:
    """The browser is back from the server's page. What went wrong, or ``None``."""
    done = sign_ins.finish(factory, query)
    if done is None:
        return reason("mcp_sign_in_refused")
    item_id, user_id, why = done
    if why is None:
        look = (factory, item_id, user_id)
        threading.Thread(target=_look_at, args=look, name="mcp-signed-in", daemon=True).start()
    return why


def _look_at(factory: sessionmaker[Session], item_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Now it says which tools it has."""
    try:
        with factory() as session:
            row = session.get(ToolkitItem, item_id)
            ctx = workspace.member_context(session, row.workspace_id, user_id) if row is not None else None
            if row is None or ctx is None:
                return
            applying.audit_change(session, ctx, "toolkit.updated", row, fields=["sign_in"], signed_in=True)
            test(session, ctx, item_id, None)
            session.commit()
    except AppError as exc:  # its computer is off, for example; the user can test it later
        log.info("an MCP server could not be tried after its sign-in: %s", exc.code)
    except Exception:
        log.exception("an MCP server could not be tried after its sign-in")


def renew(
    session: Session, ctx: WorkspaceContext, item_id: uuid.UUID, transport: Any, *, replace: bool = False
) -> ToolkitRenewed:
    """Bring a skill from GitHub to its newest version. The old one stays in the backups. What somebody has
    changed in it is only replaced when they say so."""
    row = _to_change(session, ctx, item_id)
    if row.kind != "skill" or not row.origin:
        raise Conflict.because(reason("toolkit_not_from_github"))
    origin = dict(row.origin)
    name, device_id, version = row.name, row.device_id, row.version
    session.commit()
    place = github.Place(origin["repo"], origin["path"], origin["ref"])
    try:
        if github.latest(place, transport=transport) == origin["commit"]:
            raise Conflict.because(reason("toolkit_no_update"))
        installed = origin.get("installed") or _as_installed(place, origin["commit"], transport)
        if device_id is not None and not replace:
            _require_untouched(session, ctx, device_id, name, installed)
        repository = github.take(place, transport=transport)
        found = next((skill for skill in repository.skills() if skill.path == place.path), None)
        if found is None:
            raise Conflict.because(reason("toolkit_no_skill"))
        files = repository.files(found.path)
    except EditFailed as exc:
        raise AppError.because(reason(exc.code)) from None
    backup = None
    if device_id is not None:
        (done,) = applying.apply(session, ctx, device_id, [applying.files_change(name, files)], label=name)
        backup = done.get("backup")
    row = session.get_one(ToolkitItem, item_id)
    if device_id is None:
        row.package, row.files, row.description = packages.save(files), sorted(files), found.description
    fresh, row.version = skills.fingerprints(files), found.version or repository.commit[:7]
    last = _difference(installed or {}, fresh) | {
        "version_before": version,
        "version": row.version,
        "at": utcnow().isoformat(),
        "backup": backup,
    }
    row.origin = {**origin, "commit": repository.commit, "installed": fresh, "last": last}
    row.update_to = None
    applying.audit_change(session, ctx, "toolkit.updated", row, version=row.version)
    session.flush()
    shown = applying.shown(session, row)
    return ToolkitRenewed(**shown.model_dump(), last_update=showing.last_update(row))


def _as_installed(place: github.Place, commit: str, transport: Any) -> dict[str, str] | None:
    """For a skill installed before its fingerprints were kept: the same version is asked for once more.
    ``None``: it is not there any more."""
    try:
        then = github.take(github.Place(place.repo, place.path, commit), transport=transport)
        return skills.fingerprints(then.files(place.path)) or None
    except EditFailed:
        return None


def _require_untouched(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, name: str, installed: dict[str, str] | None
) -> None:
    if installed is None:
        raise Conflict.because(reason("toolkit_maybe_changed"))
    check = {"skill": name, "installed": installed}
    answer = asking.ask(session, ctx, device_id, "toolkit_scan", {"check": check})
    changed = answer.get("changed") or []  # a computer with an earlier version does not say
    if changed:
        raise Conflict.because(
            reason("toolkit_changed_here", count=len(changed)), details={"files": changed[:NAMED]}
        )


def _difference(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    added = sorted(after.keys() - before.keys()) if before else []
    return {
        "added": added[:NAMED],
        "changed": sorted(name for name in after.keys() & before.keys() if after[name] != before[name])[
            :NAMED
        ],
        "removed": sorted(before.keys() - after.keys())[:NAMED],
        "scripts": [name for name in added if skills.is_script(name)][:NAMED],
    }


# ------------------------------------------------------------------ sources


def list_sources(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> list[ToolkitSourceOut]:
    return showing.sources(session, ctx.workspace_id, device_id)


def save_sources(session: Session, ctx: WorkspaceContext, data: Sequence[ToolkitSourceIn]) -> None:
    """Which tools the page reads, for everybody in the workspace. So it is for admins."""
    workspace.require(ctx, "toolkit.share")
    row = get_or_add(session, ToolkitSettings, ctx.workspace_id, sources_off=[])
    row = hold_row(session, ToolkitSettings, ctx.workspace_id) or row  # one list for all: no change is lost
    off = set(row.sources_off)
    for source in data:
        (off.discard if source.enabled else off.add)(source.id)
    row.sources_off = sorted(off)
    session.flush()
