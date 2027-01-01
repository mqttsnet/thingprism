"""Atomic, backup-first `.env` block editing for CLI config switching.

Only the lines between ``# thingprism:start`` and ``# thingprism:end`` are touched; all user
variables and comments outside the managed block stay intact, and reverting removes only our block.
"""

from collections.abc import Mapping
from pathlib import Path

from thingprism.integrations.toolkit import editing

START = "# thingprism:start"
END = "# thingprism:end"


def _quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "")
    return f'"{escaped}"'


def _unquote(raw: str) -> str:
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        return text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return text


def _strip_block(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    inside = False
    if END not in (line.strip() for line in lines):
        return text.replace(START, "").strip("\n") + "\n" if START in text else text
    for line in lines:
        stripped = line.strip()
        if stripped == START:
            inside = True
            continue
        if stripped == END:
            inside = False
            continue
        if not inside:
            out.append(line)
    # Trim trailing blank lines left around the removed block.
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out) + ("\n" if out else "")


def apply_env_block(path: Path, values: Mapping[str, str], backups: Path) -> Path:
    """Atomically upsert the managed ``# thingprism`` block in ``path`` after a backup."""
    block_lines = [START, *(f"{key}={_quote(val)}" for key, val in values.items() if val), END]
    block = "\n".join(block_lines) + "\n"

    def edit(text: str) -> str:
        kept = _strip_block(text)
        if kept and not kept.endswith("\n\n"):
            kept = kept.rstrip("\n") + "\n\n"
        return kept + block

    editing.change(path, edit, backups)
    return path


def read_env_block(path: Path) -> tuple[dict[str, str], bool]:
    """Read key-value pairs from ``path`` and report whether our managed block is present."""
    if not path.is_file():
        return {}, False
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return {}, False
    values: dict[str, str] = {}
    managed = False
    for line in lines:
        stripped = line.strip()
        if stripped == START:
            managed = True
            continue
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, val = stripped.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        if key:
            values[key] = _unquote(val)
    return values, managed


def revert_env_block(path: Path, backups: Path) -> Path | None:
    """Without our block again; None when there was none."""
    if not path.is_file():
        return None
    return path if editing.change(path, _strip_block, backups, leaving=True) else None
