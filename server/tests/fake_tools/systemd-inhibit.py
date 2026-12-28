"""A fake ``systemd-inhibit``: writes down how it was called and runs the command it was given, as long as
that runs."""

import subprocess
import sys

from common import record, settings

args = sys.argv[1:]
command = [a for a in args if not a.startswith("--") or a.startswith("--pid=")]
if settings().get("no_logind"):
    sys.exit("Failed to inhibit: no such service")
child = subprocess.Popen(command)  # noqa: S603 - what it is there for
record("systemd-inhibit", child=child.pid)
sys.exit(child.wait())
