"""Content-addressed file storage for blobs: ``<root>/ab/cd/<sha256>``.

A blob file never changes once written. Uploads stream into ``<root>/.tmp`` and are moved into place
with an atomic rename, so a reader never sees a partial file. S3 can implement the same interface later.
"""

import os
import re
import time
from pathlib import Path

from thingprism.core.ids import uuid7

_SHA256 = re.compile(r"[0-9a-f]{64}")


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.temp_dir = root / ".tmp"
        self.temp_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    def path(self, sha256: str) -> Path:
        if not _SHA256.fullmatch(sha256):
            raise ValueError(f"not a sha256 digest: {sha256!r}")
        return self.root / sha256[:2] / sha256[2:4] / sha256

    def new_temp(self) -> Path:
        return self.temp_dir / f"{uuid7().hex}.part"

    def commit(self, temp: Path, sha256: str) -> Path:
        """Move a finished upload into place. An existing blob with the same digest is kept."""
        target = self.path(sha256)
        if target.is_file():
            temp.unlink(missing_ok=True)
            return target
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.replace(temp, target)
        return target

    def exists(self, sha256: str) -> bool:
        return self.path(sha256).is_file()

    def delete(self, sha256: str) -> None:
        self.path(sha256).unlink(missing_ok=True)

    def remove_stale_temp(self, older_than_seconds: float = 86400) -> int:
        """Delete uploads that were interrupted long ago. Recent ones may still be in flight elsewhere."""
        cutoff = time.time() - older_than_seconds
        removed = 0
        for part in self.temp_dir.glob("*.part"):
            try:
                if part.stat().st_mtime < cutoff:
                    part.unlink()
                    removed += 1
            except FileNotFoundError:
                continue
        return removed
