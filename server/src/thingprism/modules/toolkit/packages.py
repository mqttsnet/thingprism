"""The files of a workspace's skills, kept as archives next to the database, named by their content."""

import hashlib
import io
import os
import zipfile
from collections.abc import Mapping
from pathlib import Path

_folder: Path | None = None


def configure(data_dir: Path) -> None:
    global _folder
    _folder = data_dir / "toolkit"


def _place(name: str) -> Path:
    if _folder is None:  # pragma: no cover - configured when the app is made
        raise RuntimeError("modules.toolkit.packages is not configured")
    return _folder / f"{name}.zip"


def save(files: Mapping[str, bytes]) -> str:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            # A fixed time, so that the same files always make the same archive.
            archive.writestr(zipfile.ZipInfo(path, (2020, 1, 1, 0, 0, 0)), files[path])
    name = hashlib.sha256(data.getvalue()).hexdigest()
    place = _place(name)
    if not place.exists():
        place.parent.mkdir(parents=True, exist_ok=True)
        fresh = place.with_suffix(f".{os.getpid()}.new")
        fresh.write_bytes(data.getvalue())
        os.replace(fresh, place)
    return name


def load(name: str) -> dict[str, bytes]:
    with zipfile.ZipFile(_place(name)) as archive:
        return {info.filename: archive.read(info) for info in archive.infolist() if not info.is_dir()}
