"""Desktop sidecar entry point: the ThingPrism server, with the web UI bundled next to it."""

import os
import sys
from pathlib import Path

bundle = getattr(sys, "_MEIPASS", None)
if bundle:
    os.environ.setdefault("THINGPRISM_WEB_DIST", str(Path(bundle) / "web"))
# Updates of the desktop app are new installers, not `docker compose pull`.
os.environ.setdefault("THINGPRISM_DEPLOYMENT", "desktop")

from thingprism.cli import main  # noqa: E402 - the environment must be set first

main()
