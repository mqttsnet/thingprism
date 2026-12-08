"""Module boundary rules (docs/product-blueprint.md §3), checked on every test run.

1. A module may import another module only through its ``service`` or ``schemas``.
2. ``core`` and ``integrations`` never import ``modules``.
3. ``runner`` never imports ``modules`` (it talks to the server through the runner protocol).
"""

import ast
from pathlib import Path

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
