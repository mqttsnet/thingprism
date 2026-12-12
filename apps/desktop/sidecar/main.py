"""Desktop sidecar entry point: the ThingPrism server, with the web UI bundled next to it."""

import os
import sys
from pathlib import Path

bundle = getattr(sys, "_MEIPASS", None)
if bundle:
    os.environ.setdefault("THINGPRISM_WEB_DIST", str(Path(bundle) / "web"))
# Updates of the desktop app are new installers, not `docker compose pull`.
os.environ.setdefault("THINGPRISM_DEPLOYMENT", "desktop")

if sys.argv[1:] == ["--check-time-zones"]:
    # The build runs this (scripts/build-sidecar.mjs): AI tasks and schedules need time-zone data, and
    # the frozen server must carry its own, since the system may have none.
    import zoneinfo

    zoneinfo.reset_tzpath(to=[])
    for name in ("Asia/Shanghai", "America/New_York", "UTC"):
        zoneinfo.ZoneInfo(name)
    print("time zones: bundled")
    sys.exit(0)

from thingprism.cli import main  # noqa: E402 - the environment must be set first

main()
