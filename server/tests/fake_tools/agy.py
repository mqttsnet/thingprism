"""A fake ``agy``: ``login --status``, ``usage`` and the conversation. Its sign-in is not in a file: like
the real one it is one per computer, here a setting of the tests."""

import json
import sys

from common import load, record, settings, stay


def main() -> None:
    args, how = sys.argv[1:], settings()
    if args[:1] in (["--version"], ["version"]):
        print("1.6.2")
    elif args[:2] == ["login", "--status"]:
        record("agy", mode="status")
        sys.exit(0 if how.get("agy_signed_in", True) else 1)
    elif args[:1] == ["usage"]:
        record("agy", mode="usage")
        if not how.get("agy_signed_in", True):
            sys.exit(1)
        print(json.dumps(how.get("agy_usage", {})))
    else:
        load()
        record("agy", mode="interactive")
        stay(lambda: None)


main()
