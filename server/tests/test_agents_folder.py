"""What AI tools read about this repository (``AGENTS.md``, ``.agents/``): it leads somewhere, every tool
finds it, and nothing private is in it, as the repository is public."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / ".agents"
SKILLS = sorted(path.parent for path in FOLDER.glob("skills/*/SKILL.md"))
PAGES = [ROOT / "AGENTS.md", *sorted(FOLDER.rglob("*.md"))]
LINK = re.compile(r"\]\((?!https?://|#)([^)#\s]+)")
PRIVATE = {
    "somebody's folder": re.compile(r"/(?:Users|home)/(?!<)[\w.-]+"),
    "an e-mail address": re.compile(r"[\w.+-]+@(?!example\.(?:com|org)\b)[\w-]+\.[a-z]{2,}"),
    "a key": re.compile(r"\b(?:sk|tpg|ghp|github_pat)[-_][A-Za-z0-9_-]{16,}"),
    "a token": re.compile(r"\bBearer\s+[\w.~+/=-]{20,}", re.IGNORECASE),
    "a phone number": re.compile(r"(?<![\w.])(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?![\w.]\w)(?!\w)"),
    # Fine are: this computer, networks at home, and the addresses that are kept for examples (RFC 5737).
    "an address on the internet": re.compile(
        r"(?<![\w.])(?!0\.0\.0\.0\b|127\.|10\.|172\.(?:1[6-9]|2\d|3[01])\.|192\.168\.|169\.254\."
        r"|192\.0\.2\.|198\.51\.100\.|203\.0\.113\.)(?:\d{1,3}\.){3}\d{1,3}(?!\.?\w)"
    ),
}


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_a_page_leads_somewhere_and_tells_nothing_private(page: Path) -> None:
    text = page.read_text()
    lost = [link for link in LINK.findall(text) if not (page.parent / link).exists()]
    assert lost == []
    found = {what: pattern.findall(text) for what, pattern in PRIVATE.items() if pattern.search(text)}
    assert found == {}


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("the server at 8.8.8.8:443", {"an address on the internet"}),
        ("It was 172.32.0.1.", {"an address on the internet"}),
        ("call 13800138000", {"a phone number"}),
        ("call +86 138-0013-8000.", {"a phone number"}),
        ("Authorization: Bearer " + "x" * 24, {"a token"}),
        ("127.0.0.1, 0.0.0.0, 10.1.2.3, 172.16.0.1, 172.31.9.9, 192.168.1.1 and 169.254.169.254", set()),
        ("192.0.2.1, 198.51.100.7 and 203.0.113.9", set()),
        ("version 0.2.2, macOS 27.3.0, at 1767290000000 ms, `Authorization: Bearer <key>`", set()),
    ],
)
def test_what_counts_as_private(text: str, what: set[str]) -> None:
    assert {name for name, pattern in PRIVATE.items() if pattern.search(text)} == what


def test_every_rule_and_lesson_is_named_where_everybody_begins() -> None:
    """A file nobody is led to is not read."""
    begin = (ROOT / "AGENTS.md").read_text()
    pages = [
        *FOLDER.glob("rules/*.md"),
        *FOLDER.glob("lessons/*.md"),
        *(skill / "SKILL.md" for skill in SKILLS),
    ]
    assert [str(page.relative_to(ROOT)) for page in pages if str(page.relative_to(ROOT)) not in begin] == []


@pytest.mark.parametrize("skill", SKILLS, ids=lambda skill: skill.name)
def test_a_skill_can_be_found_by_every_tool(skill: Path) -> None:
    head = re.match(r"---\nname: (\S+)\ndescription: (.+)\n---\n", (skill / "SKILL.md").read_text())
    assert head is not None, "name and description come first"
    assert head[1] == skill.name
    assert 40 < len(head[2]) <= 1024, "a tool decides by it whether to open the rest"
    link = ROOT / ".claude" / "skills" / skill.name
    # Where symbolic links are switched off (Windows), git writes their target into a file.
    target = link.resolve() if link.is_dir() else (link.parent / link.read_text().strip()).resolve()
    assert target == skill.resolve()


def test_there_are_no_links_to_skills_that_are_gone() -> None:
    links = sorted(p.name for p in (ROOT / ".claude" / "skills").iterdir() if not p.name.startswith("."))
    assert links == [skill.name for skill in SKILLS]
