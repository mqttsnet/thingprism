"""Every notice leads somewhere: its link is a page the web app has, with a query that page reads. And every
notice says how it is shown. Both are read from the sources, so a new one cannot be forgotten."""

import ast
import re
from collections.abc import Iterator
from pathlib import Path

from thingprism.modules.notifications.schemas import Category

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "server" / "src" / "thingprism" / "modules"
FEATURES = ROOT / "apps" / "web" / "src" / "features"
SENDS = {"notify", "notify_admins", "notify_users", "notify_superadmins"}


def _calls() -> Iterator[tuple[str, ast.Call]]:
    """Every place that tells somebody something."""
    for path in sorted(MODULES.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            if isinstance(node, ast.Call):
                called = node.func
                name = called.attr if isinstance(called, ast.Attribute) else getattr(called, "id", "")
                if name in SENDS:
                    yield f"{path.relative_to(MODULES)}:{node.lineno}", node


def test_every_notice_has_a_card() -> None:
    calls = list(_calls())
    assert len(calls) > 20
    without = [where for where, call in calls if not any(k.arg == "card" for k in call.keywords)]
    assert without == [], "say who it is about and one line for the screen: ``card=Card(…)``"


# ---------------------------------------------------------------- the pages of the web app


def _pages() -> dict[str, set[str]]:
    """Path below ``/w/<workspace>/`` -> the parts of a query that page reads."""
    pages: dict[str, set[str]] = {"": set()}
    for file in sorted(FEATURES.glob("*/routes.ts")):
        source = file.read_text()
        starts = [m.start() for m in re.finditer(r"^\s*path: '", source, re.MULTILINE)]
        reads = "\n".join(f.read_text() for f in file.parent.rglob("*") if f.suffix in {".ts", ".vue"})
        queries = set(re.findall(r"useQueryParam(?:<[^(]*>)?\('(\w+)'\)", reads))
        queries |= set(re.findall(r"route\.query\.(\w+)", reads))
        for start, end in zip(starts, [*starts[1:], len(source)], strict=True):
            about = source[start:end]
            path = re.search(r"path: '([^']+)'", about)
            if path is None or path[1].startswith("/"):
                continue
            pages[f"settings/{path[1]}" if "settings: {" in about else path[1]] = queries
    return pages


def _links() -> dict[str, str]:
    """Where it is written -> the link, with ``*`` for what is filled in."""
    found: dict[str, str] = {}
    for path in sorted(MODULES.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
            text = ""
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
            elif isinstance(node, ast.JoinedStr):
                text = "".join(str(v.value) if isinstance(v, ast.Constant) else "*" for v in node.values)
            if re.match(r"/w/(\*|-)", text):
                found[f"{path.relative_to(MODULES)}:{getattr(node, 'lineno', 0)}"] = text
    return found


def test_links_lead_to_pages_that_read_them() -> None:
    pages, links = _pages(), _links()
    assert len(pages) > 20 and len(links) > 15
    wrong: dict[str, str] = {}
    for where, link in links.items():
        path, _, query = re.sub(r"^/w/(\*|-)/?", "", link).partition("?")
        if path not in pages:
            wrong[where] = f"{link}: no page"
        elif query and not {part.split("=")[0] for part in query.split("&")} <= pages[path]:
            wrong[where] = f"{link}: the page does not read that query"
    assert wrong == {}


def test_every_category_is_told_somewhere() -> None:
    told = {
        node.attr
        for path in MODULES.rglob("*.py")
        if path.parent.name != "notifications" or path.name == "service.py"
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Attribute) and getattr(node.value, "id", "") == "Category"
    }
    # Announcements have a list of their own.
    assert {category.name for category in Category} - told == {"ANNOUNCEMENT"}
