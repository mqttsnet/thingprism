"""The environment for every program we start, our own helpers included.

Ours holds what this installation is locked with: the service key, the database's address, the password of
the mail server. A program that is started without saying otherwise inherits all of it, and an AI tool, a
browser or a tool server could read it there, or show it to somebody who asks for ``env``. So nothing is
started without ``env=``; ``tests/test_architecture.py`` looks after that.
"""

import os
from collections.abc import Mapping

OURS = "THINGPRISM_"


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """``environ``, this program's own if not given, without our settings. What one of our helpers needs to
    know is told to it as an argument or in a file."""
    given = os.environ if environ is None else environ
    return {name: value for name, value in given.items() if not name.upper().startswith(OURS)}
