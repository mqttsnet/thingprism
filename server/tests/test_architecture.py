"""Module boundary rules, checked on every test run.

1. A module may import another module only through its ``service`` or ``schemas``.
2. ``core`` and ``integrations`` never import ``modules``.
3. ``runner`` never imports ``modules`` (it talks to the server through the runner protocol).

Also: every program is started with an environment that was chosen for it, every route's database
session commits before the response is sent, and every workspace-scoped route belongs to a workspace
feature unless every workspace needs it.
"""

import ast
from pathlib import Path

from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from thingprism.core.db import get_session

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "thingprism"
PUBLIC = {"service", "schemas"}


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _violations() -> list[str]:
    problems: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = path.relative_to(PACKAGE).parts
        area = parts[0]
        for name in _imports(path):
            if not name.startswith("thingprism.modules."):
                continue
            target = name.split(".")
            other_module = area == "modules" and len(target) >= 4 and target[2] != parts[1]
            if area in {"core", "integrations", "runner"} or (other_module and target[3] not in PUBLIC):
                problems.append(f"{path.relative_to(PACKAGE)} imports {name}")
    return problems


def test_module_boundaries() -> None:
    assert _violations() == []


STARTS = {
    "subprocess": {"Popen", "run", "call", "check_call", "check_output"},
    "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
}


def _starts() -> list[tuple[str, ast.Call]]:
    """Every place that starts a program: file, line and call."""
    return [
        (f"{path.relative_to(PACKAGE)}:{node.lineno}", node)
        for path in sorted(PACKAGE.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path)))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.attr in STARTS.get(node.func.value.id, ())
    ]


def test_no_program_inherits_our_settings() -> None:
    """Without ``env=`` it would get the service key and the database's password (core/child_env.py)."""
    starts = _starts()
    assert len(starts) > 8
    assert [where for where, call in starts if not any(k.arg == "env" for k in call.keywords)] == []
    # And nobody passes on this program's own environment as it is.
    whole = [
        str(path.relative_to(PACKAGE))
        for path in sorted(PACKAGE.rglob("*.py"))
        if any(text in path.read_text() for text in ("**os.environ", "env=os.environ", "dict(os.environ)"))
    ]
    assert whole == []


def _routes(app: FastAPI) -> list[RouteContext]:
    """Every route with its whole path. ``app.routes`` holds only the routers, since FastAPI keeps them
    nested; a rule that loops over nothing would agree with everything, hence the floor."""
    found = [c for c in iter_route_contexts(app.routes) if isinstance(c.original_route, APIRoute)]
    assert len(found) > 200
    return found


def test_sessions_commit_before_the_response_is_sent(app: FastAPI) -> None:
    """Every route uses ``core.db.DB``: a session with the default scope would commit only after
    the response has gone out, so the client could read stale data or miss a failed commit."""
    late: list[str] = []

    def walk(route: str, dependant: Dependant) -> None:
        for sub in dependant.dependencies:
            if sub.call is get_session and sub.scope != "function":
                late.append(f"{route} ({dependant.name or 'endpoint'})")
            walk(route, sub)

    for route in _routes(app):
        walk(f"{sorted(route.methods or ())} {route.path}", route.dependant)
    assert late == []


def test_schema_names_are_unique(app: FastAPI) -> None:
    """Two modules exposing a model with the same class name get long generated names
    (``thingprism__modules__…``) in the contract and the web types. Name them apart."""
    names = app.openapi()["components"]["schemas"]
    assert [name for name in names if "__" in name] == []


# Every workspace has these, whatever features it was given.
BASE_TAGS = {"workspace", "audit", "notifications", "diagnostics", "logs", "live"}
# Authenticated with a personal access token; ``mcp.service.authenticate`` checks the gateway feature.
TOKEN_ROUTES = {"/api/workspaces/{workspace_id}/mcp"}


def test_workspace_routes_declare_their_feature(app: FastAPI) -> None:
    """A workspace-scoped router declares ``dependencies=[Depends(requires_feature(Feature.X))]``,
    so a workspace that was not given the feature cannot reach its data through any page."""
    ungated: list[str] = []
    for route in _routes(app):
        if not (route.path or "").startswith("/api/workspaces/{workspace_id}"):
            continue
        gated = any(
            getattr(sub.call, "__qualname__", "") == "requires_feature.<locals>.dependency"
            for sub in route.dependant.dependencies
        )
        if not gated and not BASE_TAGS & set(map(str, route.tags)) and route.path not in TOKEN_ROUTES:
            ungated.append(f"{sorted(route.methods or ())} {route.path}")
    assert ungated == []
