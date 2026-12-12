"""ThingPrism as an MCP server (Model Context Protocol, streamable HTTP transport).

An MCP client — Claude Desktop, Claude Code, Cursor, Cherry Studio… — connects to
``/api/workspaces/{id}/mcp`` with a member's personal access token and gets the same tools the AI
tasks use (``modules.agent``), limited by the member's role and the token's access level, through the
same gateway. Calls that change something are kept under AI 任务 as the token's record for the day;
publishing calls wait there until a member approves them in ThingPrism, and the client reads the
outcome with ``get_approval``. The built-in task templates are offered as prompts.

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
from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import NotFound, Unauthorized
from thingprism.core.security import token_digest
from thingprism.integrations.web import Outbound
from thingprism.modules.agent import service as agent
from thingprism.modules.agent.schemas import Risk
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import AccessToken
from .schemas import ACCESS_LABELS, Access, McpInfo, TokenCreate, TokenCreated, TokenOut

PREFIX = "tpk_"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
RISKS = {
    Access.READ: (Risk.READ,),
    Access.WRITE: (Risk.READ, Risk.WRITE),
    Access.PUBLISH: (Risk.READ, Risk.WRITE, Risk.PUBLISH),
}
TOUCH_EVERY = timedelta(minutes=1)
INSTRUCTIONS = (
    "ThingPrism 是内容创作和多平台分发工作台。用 workspace_overview 了解现状，用 list_* / get_* 查看作品、"
    "平台稿、账号和发布任务。写作类工具不会直接改动文稿，而是在编辑器里留下建议，由成员采纳。"
    "发布类工具（发布、重试、取消、改时间）不会立即执行：调用后返回 waiting_approval 和确认页面，"
    "要用户在 ThingPrism 里确认后才执行，之后用 get_approval 查看结果。调用前向用户说明要发布什么、"
    "发到哪些账号、什么时间。"
)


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
    workspace.require_feature(ctx, Feature.AI)
    return Caller(ctx, Access(row.access), row.id, row.name)


# ---------------------------------------------------------------- JSON-RPC


@dataclass
class Deps:
    box: SecretBox
    outbound: Outbound
    embedded: bool
    site: str = ""
    """This server's address as the client reached it, for links to ThingPrism's pages."""


class RPCError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle(session: Session, caller: Caller, payload: Any, deps: Deps) -> Any:
    """Answer one JSON-RPC message, or a batch. ``None`` means nothing to send (only notifications)."""
    if isinstance(payload, list):
        if not payload:
            return _error(None, -32600, "Invalid Request")
        answers = [a for a in (_one(session, caller, m, deps) for m in payload) if a is not None]
        return answers or None
    return _one(session, caller, payload, deps)


def _one(session: Session, caller: Caller, message: Any, deps: Deps) -> dict[str, Any] | None:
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
        result = _dispatch(session, caller, message["method"], params, deps)
    except RPCError as exc:
        return _error(request_id, exc.code, exc.message)
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _dispatch(session: Session, caller: Caller, method: str, params: dict[str, Any], deps: Deps) -> Any:
    match method:
        case "initialize":
            asked = params.get("protocolVersion")
            return {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                "serverInfo": {"name": "thingprism", "title": "ThingPrism", "version": __version__},
                "instructions": INSTRUCTIONS,
            }
        case "ping":
            return {}
        case "tools/list":
            return {"tools": [_tool(t) for t in agent.mcp_tools(caller.ctx, RISKS[caller.access])]}
        case "tools/call":
            return _call(session, caller, params, deps)
        case "prompts/list":
            return {
                "prompts": [
                    {"name": t.key, "title": t.name, "description": t.description, "arguments": []}
                    for t in agent.templates()
                ]
            }
        case "prompts/get":
            template = next((t for t in agent.templates() if t.key == params.get("name")), None)
            if template is None:
                raise RPCError(-32602, f"Unknown prompt: {params.get('name')}")
            return {
                "description": template.description,
                "messages": [{"role": "user", "content": {"type": "text", "text": template.goal}}],
            }
        case _:
            raise RPCError(-32601, f"Method not found: {method}")


def _tool(tool: Any) -> dict[str, Any]:
    risk = tool.risk
    return {
        "name": tool.name,
        "title": tool.title,
        "description": tool.description,
        "inputSchema": tool.schema(),
        "annotations": {
            "title": tool.title,
            "readOnlyHint": risk == Risk.READ,
            "destructiveHint": risk == Risk.PUBLISH,
            "idempotentHint": risk == Risk.READ,
            "openWorldHint": risk == Risk.PUBLISH or tool.name in ("web_search", "check_logins"),
        },
    }


def _call(session: Session, caller: Caller, params: dict[str, Any], deps: Deps) -> dict[str, Any]:
    name = params.get("name")
    arguments = params.get("arguments")
    if not isinstance(name, str):
        raise RPCError(-32602, "tools/call needs a tool name")
    if arguments is not None and not isinstance(arguments, dict):
        raise RPCError(-32602, "arguments must be an object")
    if name not in {t.name for t in agent.mcp_tools(caller.ctx, RISKS[caller.access])}:
        raise RPCError(-32602, f"Unknown tool: {name}")
    result = agent.mcp_call(
        session,
        caller.ctx,
        name,
        arguments or {},
        risks=RISKS[caller.access],
        token_id=caller.token_id,
        token_name=caller.token_name,
        box=deps.box,
        outbound=deps.outbound,
        embedded=deps.embedded,
        site=deps.site,
    )
    if not result.ok:
        return {"content": [{"type": "text", "text": result.error or "出错了"}], "isError": True}
    output = result.output or {}
    return {
        "content": [{"type": "text", "text": agent.output_text(output)}],
        "structuredContent": output,
        "isError": False,
    }
