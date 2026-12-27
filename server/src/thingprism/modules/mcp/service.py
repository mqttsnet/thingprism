"""Personal access tokens: with one, a member's own programs connect over MCP and get what the member's
role and the token's access level allow."""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import NotFound, Unauthorized
from thingprism.core.security import token_digest
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .callers import Caller
from .models import AccessToken
from .rpc import PROTOCOL_VERSIONS
from .schemas import ACCESS_LABELS, Access, McpInfo, TokenCreate, TokenCreated, TokenOut

PREFIX = "tpk_"
TOUCH_EVERY = timedelta(minutes=1)


# ---------------------------------------------------------------- tokens


def info(ctx: WorkspaceContext) -> McpInfo:
    return McpInfo(
        path=f"/api/workspaces/{ctx.workspace_id}/mcp",
        protocol_versions=list(PROTOCOL_VERSIONS),
        server_name="thingprism",
    )


def _active(row: AccessToken) -> bool:
    return row.revoked_at is None and (row.expires_at is None or row.expires_at > utcnow())


def _outs(session: Session, rows: list[AccessToken]) -> list[TokenOut]:
    names = identity.display_names(session, {r.user_id for r in rows})
    return [
        TokenOut(
            id=r.id,
            name=r.name,
            hint=r.hint,
            access=Access(r.access),
            access_label=ACCESS_LABELS[Access(r.access)],
            user_id=r.user_id,
            user_name=names.get(r.user_id, ""),
            created_at=r.created_at,
            expires_at=r.expires_at,
            last_used_at=r.last_used_at,
            revoked_at=r.revoked_at,
            active=_active(r),
        )
        for r in rows
    ]


def _admin(ctx: WorkspaceContext) -> bool:
    return ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]


def list_tokens(session: Session, ctx: WorkspaceContext) -> list[TokenOut]:
    """The member's own tokens; admins see every member's, to revoke one that leaked."""
    query = select(AccessToken).where(AccessToken.workspace_id == ctx.workspace_id)
    if not _admin(ctx):
        query = query.where(AccessToken.user_id == ctx.user.id)
    return _outs(session, list(session.scalars(query.order_by(AccessToken.created_at.desc()))))


def create_token(session: Session, ctx: WorkspaceContext, data: TokenCreate) -> TokenCreated:
    token = PREFIX + secrets.token_urlsafe(32)
    row = AccessToken(
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        name=data.name.strip(),
        token_digest=token_digest(token),
        hint=f"{token[:8]}…{token[-4:]}",
        access=data.access.value,
        expires_at=utcnow() + timedelta(days=data.expires_in_days) if data.expires_in_days else None,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        ctx,
        "mcp.token_created",
        target_type="access_token",
        target_id=row.id,
        target_label=row.name,
        details={"access": row.access},
    )
    return TokenCreated(**_outs(session, [row])[0].model_dump(), token=token)


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Their tokens would be refused anyway, but come back to life when they are invited again."""
    mine = (AccessToken.workspace_id == workspace_id, AccessToken.user_id == user_id)
    session.execute(
        update(AccessToken).where(*mine, AccessToken.revoked_at.is_(None)).values(revoked_at=utcnow())
    )


def revoke_token(session: Session, ctx: WorkspaceContext, token_id: uuid.UUID) -> TokenOut:
    row = session.get(AccessToken, token_id)
    if row is None or row.workspace_id != ctx.workspace_id or not (row.user_id == ctx.user.id or _admin(ctx)):
        raise NotFound("令牌不存在", code="token_not_found")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        audit.record(
            session,
            ctx,
            "mcp.token_revoked",
            target_type="access_token",
            target_id=row.id,
            target_label=row.name,
        )
    session.flush()
    return _outs(session, [row])[0]


def authenticate(session: Session, workspace_id: uuid.UUID | None, authorization: str | None) -> Caller:
    """The member behind a bearer token, with their role as it is now. Without ``workspace_id`` the
    token decides which workspace it is."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.startswith(PREFIX):
        raise Unauthorized("需要个人访问令牌：在「设置 → MCP 与令牌」里创建", code="token_required")
    row = session.scalar(select(AccessToken).where(AccessToken.token_digest == token_digest(token.strip())))
    if row is None or workspace_id not in (None, row.workspace_id) or not _active(row):
        raise Unauthorized("令牌无效、已过期或已撤销", code="token_invalid")
    role = workspace.role_of(session, row.workspace_id, row.user_id)
    users = identity.users_by_id(session, [row.user_id])
    user = users.get(row.user_id)
    if role is None or user is None:
        raise Unauthorized("令牌的主人已不是这个工作区的成员", code="token_member_gone")
    now = utcnow()
    if row.last_used_at is None or now - row.last_used_at > TOUCH_EVERY:
        row.last_used_at = now
    ctx = workspace.context(session, row.workspace_id, user, role)
    workspace.require_feature(ctx, Feature.GATEWAY)
    return Caller(ctx, Access(row.access), row.id, row.name)
