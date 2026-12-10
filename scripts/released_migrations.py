#!/usr/bin/env python3
"""Released migrations never change.

``server/src/thingprism/migrations/released.txt`` lists every migration file that a published image
ships, with its SHA-256. Users' databases have run those migrations, so changing, renaming or
deleting one, or reusing its number for something else, splits their history from the code's.

  released_migrations.py          every listed migration is present and unchanged (also a server test)
  released_migrations.py --all    ... and every migration file is listed (the Release workflow)
  released_migrations.py --add    list the migration files that are not listed yet (before a release)

Standard library only.
"""

import hashlib
import sys
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parent.parent / "server/src/thingprism/migrations"
VERSIONS = MIGRATIONS / "versions"
RELEASED = MIGRATIONS / "released.txt"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def released() -> dict[str, str]:
    """file name -> SHA-256, in file order."""
    entries: dict[str, str] = {}
    for line in RELEASED.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            digest, name = line.split()
            entries[name] = digest
    return entries


def problems(require_all: bool) -> list[str]:
    listed = released()
    files = sorted(p.name for p in VERSIONS.glob("*.py"))
    found = []
    for name, digest in listed.items():
        path = VERSIONS / name
        if not path.exists():
            found.append(f"{name} is released but missing: never delete or rename a released migration")
        elif sha256(path) != digest:
            found.append(f"{name} is released but changed: add a new migration instead of editing it")
    if sorted(listed) != files[: len(listed)]:
        found.append("released.txt must list the oldest migrations, in order, with no gaps")
    if require_all:
        unlisted = [name for name in files if name not in listed]
        if unlisted:
            found.append(
                f"not in released.txt: {', '.join(unlisted)}. Run `make release-migrations` and commit "
                "released.txt before publishing: once an image ships them, they must not change"
            )
    return found


def main() -> int:
    if "--add" in sys.argv[1:]:
        missing = problems(require_all=False)
        if missing:
            print("\n".join(missing), file=sys.stderr)
            return 1
        listed = released()
        added = [p for p in sorted(VERSIONS.glob("*.py")) if p.name not in listed]
        with RELEASED.open("a") as manifest:
            for path in added:
                manifest.write(f"{sha256(path)}  {path.name}\n")
        print("\n".join(f"released: {p.name}" for p in added) or "every migration is already listed")
        return 0
    found = problems(require_all="--all" in sys.argv[1:])
    for problem in found:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
