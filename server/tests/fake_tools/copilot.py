"""A fake ``copilot``: the version and the session. Its sign-in is in the system's key store, so there is
nothing here that says who is signed in."""

import sys

from common import load, record, stay


def main() -> None:
    if sys.argv[1:2] in (["--version"], ["-v"], ["version"]):
        print("GitHub Copilot CLI 1.0.129")
        return
    load()
    record("copilot", mode="interactive")
    stay(lambda: None)


main()
