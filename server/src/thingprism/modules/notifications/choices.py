"""How each kind of notification reaches a person: whether it pops up, with a sound, by mail."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.modules.identity.schemas import PlatformRole
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import NotificationPreference
from .schemas import (
    BY_MAIL,
    CATEGORY_LABELS,
    FOLLOWS,
    FOR_OWNERS,
    FOR_SUPERADMINS,
    LOOKED_AFTER,
    ONLY_WITH_THE_RIGHT,
    Category,
    CategoryPreference,
    NotificationPreferences,
    PreferencesUpdate,
)

NO_BANNER = frozenset({Category.ACCOUNT_SWITCHED})
"""Went well by itself: it is in the inbox, and nobody has to look up."""
WITH_SOUND = frozenset({Category.WAITING, Category.PROXY_PROBLEM})
"""Work stands still until somebody does something."""


@dataclass(frozen=True, slots=True)
class Choice:
    banner: bool
    sound: bool
    email: bool


def choice(row: NotificationPreference | None, category: Category) -> Choice:
    key = FOLLOWS.get(category, category)
    chosen = (row.choices or {}).get(key.value, {}) if row is not None else {}
    return Choice(
        banner=bool(chosen.get("banner", key not in NO_BANNER)),
        sound=bool(chosen.get("sound", key in WITH_SOUND)),
        email=category in BY_MAIL and (row is None or key.value not in (row.muted or [])),
    )


def of_people(
    session: Session, workspace_id: uuid.UUID, user_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, NotificationPreference]:
    """Only of those who changed anything."""
    rows = session.scalars(
        select(NotificationPreference).where(
            NotificationPreference.workspace_id == workspace_id, NotificationPreference.user_id.in_(user_ids)
        )
    )
    return {row.user_id: row for row in rows}


def _offered(ctx: WorkspaceContext) -> list[Category]:
    hidden = set(FOLLOWS)
    if ctx.user.platform_role != PlatformRole.SUPERADMIN:
        hidden |= FOR_SUPERADMINS
    held = workspace.permissions_of(ctx)
    hidden |= {category for category in ONLY_WITH_THE_RIGHT if LOOKED_AFTER[category] not in held}
    if ctx.role != Role.OWNER:
        hidden |= FOR_OWNERS
    return [c for c in CATEGORY_LABELS if c not in hidden]


def read(session: Session, ctx: WorkspaceContext, *, mail_enabled: bool) -> NotificationPreferences:
    row = session.get(NotificationPreference, (ctx.workspace_id, ctx.user.id))
    categories = []
    for category in _offered(ctx):
        now = choice(row, category)
        label, description = CATEGORY_LABELS[category]
        categories.append(
            CategoryPreference(
                key=category,
                label=label,
                description=description,
                banner=now.banner,
                sound=now.sound,
                email=now.email if category in BY_MAIL else None,
            )
        )
    return NotificationPreferences(
        email=ctx.user.email,
        mail_enabled=mail_enabled,
        categories=categories,
        quiet_in_front=row.quiet_in_front if row is not None else True,
        everywhere=row.everywhere if row is not None else False,
    )


def update(session: Session, ctx: WorkspaceContext, data: PreferencesUpdate) -> None:
    row = session.get(NotificationPreference, (ctx.workspace_id, ctx.user.id))
    if row is None:
        row = NotificationPreference(workspace_id=ctx.workspace_id, user_id=ctx.user.id)
        row.muted, row.choices, row.quiet_in_front, row.everywhere = [], {}, True, False
        session.add(row)
    kept = {key: dict(value) for key, value in (row.choices or {}).items()}
    muted = set(row.muted or [])
    for change in data.categories:
        key = FOLLOWS.get(change.key, change.key)
        ways = kept.setdefault(key.value, {})
        for way, default in (("banner", key not in NO_BANNER), ("sound", key in WITH_SOUND)):
            wanted = getattr(change, way)
            if wanted is None:
                continue
            if wanted == default:
                ways.pop(way, None)
            else:
                ways[way] = wanted
        if change.email is not None and key in BY_MAIL:
            (muted.discard if change.email else muted.add)(key.value)
    # New objects: a change inside a JSON column is not noticed.
    row.choices = {key: ways for key, ways in kept.items() if ways}
    row.muted = sorted(muted)
    if data.quiet_in_front is not None:
        row.quiet_in_front = data.quiet_in_front
    if data.everywhere is not None:
        row.everywhere = data.everywhere
    row.updated_at = utcnow()
    session.flush()
