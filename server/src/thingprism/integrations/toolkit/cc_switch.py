"""Which MCP servers CC Switch looks after.

It writes the servers it manages into the tools' files again whenever something changes there, so its
own list wins over ours: here such a server is only switched on and off. Skills show by their links
that they are its own; servers do not, so the names are read from its database. That is a courtesy: the
database is opened read-only, and whatever is not as expected means "none".
"""

import contextlib
import sqlite3
from pathlib import Path
from urllib.parse import quote

ID = "cc_switch"


def managed_servers(home: Path) -> frozenset[str]:
    path = home / ".cc-switch" / "cc-switch.db"
    if not path.is_file():
        return frozenset()
    names: set[str] = set()
    with contextlib.suppress(sqlite3.Error, OSError):
        link = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=1)
        with contextlib.closing(link) as database:
            names = {str(row[0]) for row in database.execute("SELECT id FROM mcp_servers LIMIT 1000")}
    return frozenset(names)
