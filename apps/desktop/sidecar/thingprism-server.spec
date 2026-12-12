# PyInstaller spec for the desktop sidecar: one executable holding the server and the built web UI.
# Run through apps/desktop/scripts/build-sidecar.mjs, which sets THINGPRISM_SIDECAR_WEB_DIST.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

web_dist = os.environ["THINGPRISM_SIDECAR_WEB_DIST"]

datas = [
    # Alembic loads migration scripts from files, so the package sources ship as data too.
    *collect_data_files("thingprism", include_py_files=True),
    # thingprism.__version__ is read from the installed package metadata.
    *copy_metadata("thingprism"),
    # Time zones of AI tasks and schedules. zoneinfo reads them from the system first, but Windows
    # has none and a Linux system may not either; PyInstaller bundles tzdata only on Windows, and only
    # when something imports it. main.py --check-time-zones proves the bundle carries it.
    *collect_data_files("tzdata"),
    (web_dist, "web"),
]
hiddenimports = [*collect_submodules("thingprism"), *collect_submodules("uvicorn"), *collect_submodules("tzdata")]

a = Analysis(
    [os.path.join(SPECPATH, "main.py")],
    datas=datas,
    hiddenimports=hiddenimports,
    # The desktop app always uses SQLite.
    excludes=["tkinter", "psycopg", "psycopg_binary", "psycopg_c", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="thingprism-server",
    # Console mode keeps stdin, which the shell uses as a lifeline. The shell starts the sidecar
    # without a console window.
    console=True,
    upx=False,
)
