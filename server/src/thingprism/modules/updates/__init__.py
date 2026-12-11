"""Update checks: how often the server looks for a newer ThingPrism release, what it found, and how
to apply it for the way this server was installed (Docker image, desktop app, source checkout).

The server never updates itself. It reads the public release list, and a super admin decides when
to pull the new image or install the new desktop package. Data is migrated by the new version when
it starts, with a backup first (see docs/release-maintenance.md).
"""
