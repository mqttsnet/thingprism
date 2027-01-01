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
}


@pytest.mark.parametrize("page", PAGES, ids=lambda page: str(page.relative_to(ROOT)))
def test_a_page_leads_somewhere_and_tells_nothing_private(page: Path) -> None:
    text = page.read_text()
    lost = [link for link in LINK.findall(text) if not (page.parent / link).exists()]
    assert lost == []
    found = {what: pattern.findall(text) for what, pattern in PRIVATE.items() if pattern.search(text)}
    assert found == {}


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
