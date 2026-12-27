"""The Model Context Protocol itself (JSON-RPC over streamable HTTP).

Each request is answered with one JSON response; there is no session and no stream started by the
server, which the transport allows.
"""

import json
from collections.abc import Sequence
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core.errors import AppError
from thingprism.core.invocation import Via, ViaKind, acting_via
from thingprism.core.schemas import Reason
from thingprism.integrations.toolkit.client import RefusedCall
from thingprism.modules.toolkit import service as toolkit
from thingprism.modules.toolkit.service import PublicServer
from thingprism.modules.workspace import service as workspace

from . import tools
from .callers import Caller
from .public import PublicServers, ServerFailed, ToolGone
from .reasons import reason
from .schemas import Access

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = (
    "ThingPrism manages this person's AI accounts. Ask it how much quota is left, which account to use "
    "next and how many tokens were used. Tools named server__tool come from other MCP servers."
)
MAX_BATCH = 50


class RPCError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


class Conversation:
    """One HTTP request of a connected program."""

    def __init__(self, session: Session, caller: Caller, public: PublicServers) -> None:
        self._session = session
        self._caller = caller
        self._public = public
        self._servers: Sequence[PublicServer] | None = None

    def answer(self, payload: Any) -> Any:
        """Answer one message, or a batch. ``None`` means nothing to send (only notifications)."""
        if not isinstance(payload, list):
            return self._one(payload)
        if not payload or len(payload) > MAX_BATCH:
            return _error(None, -32600, "Invalid Request")
        return [a for a in (self._one(message) for message in payload) if a is not None] or None

    def _one(self, message: Any) -> dict[str, Any] | None:
        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            return _error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")
        if "id" not in message:
            return None  # a notification (initialized, cancelled…): nothing to answer
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(message["id"], -32602, "params must be an object")
        try:
            result = self._dispatch(message["method"], params)
        except RPCError as exc:
            return _error(message["id"], exc.code, exc.message)
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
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
                return {"tools": [t.describe() for t in tools.offered(self._caller)] + self._others()}
            case "tools/call":
                return self._call(params)
            case _:
                raise RPCError(-32601, f"Method not found: {method}")

    # -------------------------------------------------------------- tools

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name, given = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(given, dict):
            raise RPCError(-32602, "name must be a string and arguments an object")
        tool = tools.BY_NAME.get(name)
        return self._call_public(name, given) if tool is None else self._call_own(tool, given)

    def _call_own(self, tool: tools.Tool, given: dict[str, Any]) -> dict[str, Any]:
        if why := tools.why_not(tool, self._caller):
            return _failure(why)
        try:
            asked = tool.arguments.model_validate(given)
        except ValidationError as exc:
            # Without the values: they do not belong in an error, and the program knows them.
            wrong = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
            raise RPCError(-32602, f"Invalid arguments: {wrong}"[:500]) from None
        kind = "应用" if self._caller.is_app else "MCP"
        via = Via(ViaKind.MCP, self._caller.ref_id, f"{kind} · {self._caller.name}")
        try:
            workspace.require(self._caller.ctx, tool.permission)
            # What a tool changed before it failed is taken back, as it would be for a page.
            with acting_via(via), self._session.begin_nested():
                found = tool.run(self._session, self._caller.ctx, asked)
        except AppError as exc:
            return _failure(Reason(code=exc.code, text=exc.message, params=exc.params))
        text = json.dumps(found, ensure_ascii=False)
        return {"content": [{"type": "text", "text": text}], "structuredContent": found}

    def _others(self) -> list[dict[str, Any]]:
        servers = self._published()
        found = self._public.tools(self._caller.ctx.workspace_id, servers) if servers else []
        return [tool for tool in found if self._may_call(tool)]

    def _call_public(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        here = self._caller.ctx.workspace_id
        try:
            server, tool = self._public.find(here, self._published(), name)
            if not self._may_call(tool):
                return _failure(reason("mcp_read_only"))
            return self._public.call(here, server, str(tool["name"]), given)
        except ToolGone:
            raise RPCError(-32602, f"Unknown tool: {name[:100]}") from None
        except ServerFailed as exc:
            return _failure(reason("mcp_server_failed", name=exc.server))
        except RefusedCall as exc:
            raise RPCError(-32000, exc.message or "The server refused the call") from None

    def _may_call(self, tool: dict[str, Any]) -> bool:
        """A token that only looks gets only the tools whose server says that they only look. For an
        application an admin has decided, by publishing the server and by allowing it MCP."""
        if self._caller.is_app or self._caller.access is Access.WRITE:
            return True
        notes = tool.get("annotations")
        return isinstance(notes, dict) and notes.get("readOnlyHint") is True

    def _published(self) -> Sequence[PublicServer]:
        if self._servers is None:
            self._servers = toolkit.public_servers(self._session, self._caller.ctx.workspace_id)
            self._session.commit()  # the servers may take their time; the database is not kept waiting
        return self._servers


def _failure(why: Reason) -> dict[str, Any]:
    """The tool did not work. The model reads this, so it is a result and not a protocol error."""
    return {
        "content": [{"type": "text", "text": f"{why.text} ({why.code})"}],
        "structuredContent": {"error": {"code": why.code, "text": why.text}},
        "isError": True,
    }
