"""An open page is told that a list has changed. It is not told of a thing that is not in its list."""

from typing import Any

from thingprism.modules.gateway.models import GatewayApp
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.toolkit.models import ToolkitItem

from .conftest import add_member, login_as
from .hub import Hub
from .test_live import _stream, short

__all__ = ["short"]


def test_no_id_of_what_a_member_does_not_see(hub: Hub, short: None) -> None:
    here = hub.computer()
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    hidden: list[Any] = [
        Proxy(workspace_id=hub.ws, name="p", kind="http", host="h.example", port=1, state="ok"),
        GatewayApp(workspace_id=hub.ws, name="a", icon=None, created_by=None, key_digest="d", key_hint="h"),
        ToolkitItem(workspace_id=hub.ws, kind="rule", name="r", source="team", content="x"),
    ]
    shown = ToolkitItem(
        workspace_id=hub.ws, kind="rule", name="s", source="own", content="x", device_id=here.id
    )
    login_as(hub.client, "member@example.com")
    _, begin = _stream(hub.client, hub.workspace_id)
    with hub.session() as session:
        session.add_all([*hidden, shown])
        session.flush()
        secret, open_one = [str(row.id) for row in hidden], str(shown.id)
    heard, _ = _stream(hub.client, hub.workspace_id, begin)
    assert {e["what"] for e in heard} >= {"proxies", "gateway", "toolkit"}, "their lists are asked for again"
    assert not [e for e in heard if e.get("id") in secret]
    assert open_one in [e.get("id") for e in heard]
