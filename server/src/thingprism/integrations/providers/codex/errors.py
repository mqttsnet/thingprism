"""What Codex's refusals mean for the user."""

from thingprism.core.schemas import Reason

from ..base import ToolFailed
from ..reasons import reason
from .app_server import RpcError


def explain(error: RpcError) -> Reason:
    text = error.message.lower()
    if error.unknown_method:
        return reason("tool_too_old", tool="Codex")
    if "authentication required" in text or "not logged in" in text or "refresh token" in text:
        return reason("sign_in_needed", tool="Codex")
    if "401" in text or "unauthorized" in text:
        return reason("sign_in_needed", tool="Codex")
    if "error sending request" in text or "timed out" in text or "connect" in text:
        return reason("vendor_unreachable", vendor="OpenAI")
    if "429" in text or "too many requests" in text:
        return reason("quota_too_often")
    return reason("tool_answer", tool="Codex")


def failed(error: RpcError) -> ToolFailed:
    return ToolFailed(explain(error))
