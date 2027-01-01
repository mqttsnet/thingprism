"""Using a reset of an account's quota, for its owner who has just said so.

It cannot be undone, so everything that can be wrong is looked at first, in the same run of the official
program that then asks for it: who is signed in, and in which workspace. Every answer says for certain that
it was used, that it was not, or that nobody knows.
"""

from typing import Any

from thingprism.core.db import utcnow
from thingprism.core.trace import trace
from thingprism.integrations.providers.base import Identity, ResetUnsure, ToolCall, ToolFailed
from thingprism.integrations.providers.common import who

from .instances.preparing import Preparer, check_identity
from .instances.supervisor import Supervisor
from .protocol import AccountSpec, Command, ToolSpec
from .reasons import reason
from .signing import AlreadyTold, Reply


def use(command: Command, reply: Reply, preparer: Preparer, supervisor: Supervisor) -> None:
    spec, attempt = ToolSpec.model_validate(command.payload), str(command.payload["reset"])
    account = spec.account
    provider = preparer.provider(account.provider)
    tool = provider.descriptor.name

    def told(state: str, *, why: Any = None, reading: dict[str, Any] | None = None) -> None:
        said = {"state": state, "reason": why.model_dump() if why else None}
        reply({"account_id": str(account.id), "reset": said, "reading": reading}, ok=why is None, reason=why)

    with trace(
        "account.reset_asked",
        f"请 {tool} 恢复额度",
        params={"tool": tool},
        trace_id=command.trace_id,
        workspace_id=command.workspace_id,
        refs={"account_id": account.id},
    ) as t:
        try:
            if provider.use_reset is None:
                raise ToolFailed(reason("reset_not_offered", tool=tool))
            t.step("identity", "核对登录的是不是这个账号")
            with preparer.calling(spec, in_use=supervisor.in_use) as call:

                def check(found: Identity | None) -> None:
                    _is_the_one(preparer, call, found, account, tool)
                    t.step("use", "用一次重置")

                outcome, reading = provider.use_reset(call, attempt, check, utcnow())
        except ResetUnsure as exc:
            told("unsure", why=exc.reason)
            raise AlreadyTold(exc.reason) from exc
        except ToolFailed as exc:
            told("not_used", why=exc.reason)
            raise AlreadyTold(exc.reason) from exc
        t.note("官方的回答", outcome=outcome.value)
        told(outcome.value, reading=reading.model_dump(mode="json") if reading else None)


def _is_the_one(
    preparer: Preparer, call: ToolCall, found: Identity | None, account: AccountSpec, tool: str
) -> None:
    """Stricter than before a start: there a workspace that is not told may pass."""
    check_identity(preparer.profiles, call.homes, found, account)
    key = found.key if found else None
    if not account.identity or not who.same(key, account.identity):
        raise ToolFailed(reason("reset_not_sure_who"))
    if who.parts(account.identity)[1] and key != account.identity:
        raise ToolFailed(reason("reset_workspace_untold", tool=tool))
