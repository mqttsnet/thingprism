"""Desktop sidecar entry point: the ThingPrism server, with the web UI bundled next to it."""

import os
import sys
from pathlib import Path

# On Linux the bootloader puts this folder's libraries before the system's, for this process only: whatever is
# started from here, a tool or a browser, must find its own (our libcrypto is not theirs).
if getattr(sys, "frozen", False) and "LD_LIBRARY_PATH" in os.environ:
    before = os.environ.pop("LD_LIBRARY_PATH_ORIG", "")
    if before:
        os.environ["LD_LIBRARY_PATH"] = before
    else:
        del os.environ["LD_LIBRARY_PATH"]

bundle = getattr(sys, "_MEIPASS", None)
if bundle:
    if (Path(bundle) / "web").is_dir():  # not in the program for computers without a screen
        os.environ.setdefault("THINGPRISM_WEB_DIST", str(Path(bundle) / "web"))
    if (Path(bundle) / "released").is_file():
        os.environ.setdefault("THINGPRISM_RELEASED", "true")
# Updates of the desktop app are new installers, not `docker compose pull`.
os.environ.setdefault("THINGPRISM_DEPLOYMENT", "desktop")

if sys.argv[1:] == ["--check-bundle"]:
    from check import check_bundle  # beside this file; the build runs it (scripts/build-sidecar.mjs)

    check_bundle()
    sys.exit(0)

# The helpers of windows are many: without the server's code each takes half the memory and time.
if sys.argv[1:2] == ["relay"]:
    from thingprism.integrations.proxies import relay_process

    sys.exit(relay_process.main(sys.argv[2:]))
if sys.argv[1:2] == ["screen"]:
    from thingprism.runner.screens import process as screen_process

    sys.exit(screen_process.main(sys.argv[2:]))

from thingprism.cli import main  # noqa: E402 - the environment must be set first

main()
