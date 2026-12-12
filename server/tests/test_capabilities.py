"""The capability registry checks itself against the permission catalogue (docs/ai-core.md §5.1): every
capability declares a permission the catalogue has, lives in the file of that permission's domain, and
is no riskier than the permission. Who may call it and which workspace feature it needs come only
from the permission, and the gateway offers exactly the capabilities a member's permissions allow."""

import itertools
import uuid

import pytest

from thingprism.modules.agent import gateway
from thingprism.modules.agent.capabilities import DOMAINS, MCP_DOMAINS, MCP_TOOLS, TOOLS, Tool
from thingprism.modules.agent.capabilities.base import RISK_RANK
from thingprism.modules.agent.schemas import Risk
from thingprism.modules.identity.schemas import PlatformRole, UserOut
from thingprism.modules.workspace import permissions
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext

EVERY = [*TOOLS.values(), *MCP_TOOLS.values()]
USER = UserOut(id=uuid.uuid4(), email="m@example.com", display_name="成员", platform_role=PlatformRole.USER)
FEATURE_SETS = [
    frozenset(chosen) for n in range(len(Feature) + 1) for chosen in itertools.combinations(Feature, n)
]


def _ctx(role: Role, features: frozenset[Feature]) -> WorkspaceContext:
    return WorkspaceContext(workspace_id=uuid.uuid4(), user=USER, role=role, features=features)


def test_every_capability_declares_a_permission_of_its_own_domain() -> None:
    seen: set[str] = set()
    for domain in (*DOMAINS, *MCP_DOMAINS):
        name = domain.__name__.rsplit(".", 1)[1]
        for tool in domain.CAPABILITIES:
            assert tool.permission in permissions.BY_KEY, (
                f"{tool.name}: {tool.permission} is not in the catalogue"
            )
            assert workspace.permission(tool.permission).domain == name, (
                f"{tool.name} needs {tool.permission}: it belongs in capabilities/"
                f"{workspace.permission(tool.permission).domain}.py, not {name}.py"
            )
            assert tool.name not in seen, tool.name
            seen.add(tool.name)
    assert seen == {t.name for t in EVERY}


@pytest.mark.parametrize("tool", EVERY, ids=lambda t: t.name)
def test_a_capability_is_no_riskier_than_its_permission(tool: Tool) -> None:
    """A capability may change less than its permission covers (listing execution nodes reads, under
    ``accounts.use``) but never more; a declared lower risk must really be lower."""
    granted = workspace.permission(tool.permission).risk.value
    assert tool.risk in Risk
    assert RISK_RANK[tool.risk.value] <= RISK_RANK[granted], f"{tool.name} is riskier than {tool.permission}"
    if tool.lower_risk is not None:
        assert RISK_RANK[tool.lower_risk.value] < RISK_RANK[granted], f"{tool.name}: drop lower_risk"


def test_who_may_call_a_capability_comes_from_its_permission() -> None:
    for tool in EVERY:
        entry = workspace.permission(tool.permission)
        assert tool.min_role == entry.minimum, tool.name
        assert tool.feature == entry.feature, tool.name


@pytest.mark.parametrize("role", list(Role))
def test_the_gateway_offers_what_the_permissions_allow(role: Role) -> None:
    for features in FEATURE_SETS:
        ctx = _ctx(role, features)
        held = workspace.permissions_of(ctx)
        for entry, extra in ((gateway.Entry.APP, {}), (gateway.Entry.MCP, MCP_TOOLS)):
            offered = {t.name for t in gateway.available(ctx, entry=entry)}
            expected = {t.name for t in [*TOOLS.values(), *extra.values()] if t.permission in held}
            assert offered == expected, (role, sorted(features), entry)


def test_a_refusal_names_the_missing_feature_before_the_role() -> None:
    tool = TOOLS["publish"]
    assert tool.refusal(_ctx(Role.OPERATOR, frozenset(Feature))) is None
    assert tool.refusal(_ctx(Role.VIEWER, frozenset(Feature))) == "「发布」需要运营及以上角色"
    no_publishing = frozenset(Feature) - {Feature.PUBLISHING}
    assert tool.refusal(_ctx(Role.VIEWER, no_publishing)) == "这个工作区没有开通「分发与复盘」"
