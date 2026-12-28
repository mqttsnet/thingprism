"""What the clients are built against: the OpenAPI document, and every code with its text and parameters
(``contracts/reasons.json``), which the web app has to be able to say in each of its languages.

Reasons come from the registry (``core.reasons``). The codes of errors, the names of actions and the
names of their steps are read off the source, because that is where they are: nobody has to remember to
list them.

    "low_week"        a reason, or the code of an error
    "instance.start"  an action in the log
    "step/proxy"      a step of an action, the same text wherever it is used
    "hint/used_up"    what to do about a failure
"""

import ast
from collections.abc import Iterator
from pathlib import Path

from thingprism.core import reasons
from thingprism.core.trace import registered_hints

PACKAGE = Path(__file__).parent
STEP = "step/"


def codes() -> dict[str, dict[str, object]]:
    """Code -> its parameters and its Chinese text."""
    texts = {code: min(found) for code, found in sentences().items()}
    return {code: {"params": reasons.parameters(text), "text": text} for code, text in sorted(texts.items())}


def sentences() -> dict[str, set[str]]:
    """Code -> every Chinese text it is used with. One each, or the client would tell the wrong one
    (``tests/test_contract.py``)."""
    from thingprism import app  # noqa: F401 - importing the app registers every module's reasons
    from thingprism.integrations.providers.registry import registry

    registry.all()  # and this one those of the vendors
    found: dict[str, set[str]] = {}
    for code, text in [*(reasons.registered() | registered_hints()).items(), *_from_source()]:
        found.setdefault(code, set()).add(text)
    return found


def _from_source() -> Iterator[tuple[str, str]]:
    trees = [ast.parse(p.read_text(encoding="utf-8"), str(p)) for p in sorted(PACKAGE.rglob("*.py"))]
    own = {name: code for tree in trees for name, code in _error_classes(tree)}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                yield from _from_call(node, own)


def _error_classes(tree: ast.AST) -> Iterator[tuple[str, str]]:
    """``class PoolNotFound(NotFound): code = "pool_not_found"``."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for line in node.body:
            if isinstance(line, ast.Assign) and ast.unparse(line.targets[0]) == "code":
                code = _literal(line.value)
                if code is not None:
                    yield node.name, code


def _from_call(node: ast.Call, own: dict[str, str]) -> Iterator[tuple[str, str]]:
    name = node.func.attr if isinstance(node.func, ast.Attribute) else ast.unparse(node.func)
    given = {k.arg: k.value for k in node.keywords if k.arg}
    params = _names(given.get("params"))
    if name in ("trace", "event") and len(node.args) >= 2:
        code, text = _literal(node.args[0]), _template(node.args[1], params)
        if code is not None and text is not None:
            yield code, text
    elif name == "step" and len(node.args) == 2:
        code, text = _literal(node.args[0]), _template(node.args[1], {})
        if code is not None and text is not None:
            yield STEP + code, text
    elif node.args and (code := _literal(given.get("code")) or own.get(name)) is not None:
        text = _template(node.args[0], params)
        if text is not None:
            yield code, text


def _names(params: ast.expr | None) -> dict[str, str]:
    """``params={"limit": limit}`` as ``{"limit": "limit"}``: which expression fills which parameter."""
    if not isinstance(params, ast.Dict):
        return {}
    pairs = zip(params.keys, params.values, strict=True)
    return {ast.unparse(value): name for key, value in pairs if (name := _literal(key)) is not None}


def _template(node: ast.expr, params: dict[str, str]) -> str | None:
    """The text with ``{names}`` where values go in. What has no parameter of its own is left as ``…``:
    the client cannot fill it, and shows the server's sentence instead."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if not isinstance(node, ast.JoinedStr):
        return None
    out = ""
    for part in node.values:
        if isinstance(part, ast.Constant):
            out += str(part.value)
        elif isinstance(part, ast.FormattedValue):
            name = params.get(ast.unparse(part.value))
            out += f"{{{name}}}" if name else "…"
    return out


def _literal(node: ast.expr | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None
