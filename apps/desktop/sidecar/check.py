"""What a frozen server can lose without any other sign. The build runs this on what it has made."""

import json
import os
import subprocess
import sys
import tempfile
import zoneinfo
from pathlib import Path


def check_bundle() -> None:
    # AI tasks and schedules need time-zone data, and the system may have none.
    zoneinfo.reset_tzpath(to=[])
    for name in ("Asia/Shanghai", "America/New_York", "UTC"):
        zoneinfo.ZoneInfo(name)
    print("time zones: bundled")

    # Vendors are found in their folder at run time, not imported by name.
    from thingprism.integrations.providers.registry import registry

    vendors = [provider.id for provider in registry.all()]
    if broken := registry.problems():
        raise SystemExit(f"vendors do not load: {broken}")
    if not {"codex", "claude", "openai"} <= set(vendors):
        raise SystemExit(f"vendors are missing: {vendors}")
    print(f"vendors: {len(vendors)}")

    # A part of it is compiled for each system, and it is needed only for files a tool has compressed.
    from thingprism.integrations.providers.common import packed

    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / f"some{packed.SUFFIX}"
        file.write_bytes(bytes.fromhex("28b52ffd2002110000") + b"ok")
        if b"".join(packed.chunks(file)) != b"ok":
            raise SystemExit("compressed files cannot be read")
    print("compressed files: readable")

    here = str(getattr(sys, "_MEIPASS", ""))
    if here and here in os.environ.get("LD_LIBRARY_PATH", ""):
        raise SystemExit("programs started from here would load our libraries instead of their own")
    print("libraries of other programs: their own")

    # The helpers are this program itself, started again. A relay listens and says where.
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / "relay.json"
        config.write_text(json.dumps({"kind": "http", "host": "127.0.0.1", "port": 9, "watch_pid": None}))
        relay = subprocess.Popen(  # noqa: S603 - this program itself
            [sys.executable, "relay", "--config", str(config)],
            env=dict(os.environ),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
        )
        try:
            line = relay.stdout.readline() if relay.stdout else b""
            if not isinstance(json.loads(line or b"{}").get("port"), int):
                raise SystemExit(f"the relay does not listen: {line!r}")
        finally:
            relay.kill()
            relay.wait()
    for helper in ("screen", "runner", "attach"):
        subprocess.run(  # noqa: S603 - this program itself
            [sys.executable, helper, "--help"], env=dict(os.environ), check=True, stdout=subprocess.DEVNULL
        )
    print("helpers: start")
