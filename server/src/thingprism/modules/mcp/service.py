"""ThingPrism as an MCP server (Model Context Protocol, streamable HTTP transport).

An MCP client connects to ``/api/workspaces/{id}/mcp`` with a member's personal access token and gets
the tools the member's role and the token's access level allow.

The endpoint answers each JSON-RPC request with one JSON response; it keeps no session and offers
no server-initiated stream, which the transport allows.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core.db import utcnow
from thingprism.core.errors import NotFound, Unauthorized
from thingprism.core.security import token_digest
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import AccessToken
from .schemas import ACCESS_LABELS, Access, McpInfo, TokenCreate, TokenCreated, TokenOut

PREFIX = "tpk_"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
TOUCH_EVERY = timedelta(minutes=1)
INSTRUCTIONS = "ThingPrism 管理这个人的 AI 账号：查看剩余额度，启动和切换账号。"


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


@dataclass(frozen=True)
class Caller:
    ctx: WorkspaceContext
    access: Access
    token_id: uuid.UUID
    token_name: str


def authenticate(session: Session, workspace_id: uuid.UUID, authorization: str | None) -> Caller:
    """The member behind a bearer token, with their role as it is now."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.startswith(PREFIX):
        raise Unauthorized("需要个人访问令牌：在「设置 → MCP 与令牌」里创建", code="token_required")
    row = session.scalar(select(AccessToken).where(AccessToken.token_digest == token_digest(token.strip())))
    if row is None or row.workspace_id != workspace_id or not _active(row):
        raise Unauthorized("令牌无效、已过期或已撤销", code="token_invalid")
    role = workspace.role_of(session, workspace_id, row.user_id)
    users = identity.users_by_id(session, [row.user_id])
    user = users.get(row.user_id)
    if role is None or user is None:
        raise Unauthorized("令牌的主人已不是这个工作区的成员", code="token_invalid")
    now = utcnow()
    if row.last_used_at is None or now - row.last_used_at > TOUCH_EVERY:
        row.last_used_at = now
    ctx = workspace.context(session, workspace_id, user, role)
    workspace.require_feature(ctx, Feature.GATEWAY)
    return Caller(ctx, Access(row.access), row.id, row.name)


# ---------------------------------------------------------------- JSON-RPC


class RPCError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle(session: Session, caller: Caller, payload: Any) -> Any:
    """Answer one JSON-RPC message, or a batch. ``None`` means nothing to send (only notifications)."""
    if isinstance(payload, list):
        if not payload:
            return _error(None, -32600, "Invalid Request")
        answers = [a for a in (_one(session, caller, m) for m in payload) if a is not None]
        return answers or None
    return _one(session, caller, payload)


def _one(session: Session, caller: Caller, message: Any) -> dict[str, Any] | None:
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(message.get("method"), str)
    ):
        return _error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")
    if "id" not in message:
        return None  # a notification (initialized, cancelled…): nothing to answer
    request_id = message["id"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(request_id, -32602, "params must be an object")
    try:
        result = _dispatch(session, caller, message["method"], params)
    except RPCError as exc:
        return _error(request_id, exc.code, exc.message)
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _dispatch(session: Session, caller: Caller, method: str, params: dict[str, Any]) -> Any:
    match method:
        case "initialize":
            asked = params.get("protocolVersion")
            return {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "thingprism", "title": "ThingPrism", "version": __version__},
                "instructions": INSTRUCTIONS,
            }
        case "ping":
            return {}
        case "tools/list":
            return {"tools": []}
        case "tools/call":
            raise RPCError(-32602, f"Unknown tool: {params.get('name')}")
        case _:
            raise RPCError(-32601, f"Method not found: {method}")
