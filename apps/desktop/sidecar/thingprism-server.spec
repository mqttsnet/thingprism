# PyInstaller spec for the desktop sidecar: a folder with the server and the built web UI.
# Run through apps/desktop/scripts/build-sidecar.mjs, which sets THINGPRISM_SIDECAR_WEB_DIST. Without it the
# web UI is left out: that is the program for a computer without a screen (deploy/headless).
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

web_dist = os.environ.get("THINGPRISM_SIDECAR_WEB_DIST")
name = os.environ.get("THINGPRISM_SIDECAR_NAME", "thingprism-server")

datas = [
    # Alembic loads migration scripts from files, so the package sources ship as data too.
    *collect_data_files("thingprism", include_py_files=True),
    # thingprism.__version__ is read from the installed package metadata.
    *copy_metadata("thingprism"),
    # Time zones of AI tasks and schedules. zoneinfo reads them from the system first, but Windows
    # has none and a Linux system may not either; PyInstaller bundles tzdata only on Windows, and only
    # when something imports it. main.py --check-bundle proves the bundle carries it.
    *collect_data_files("tzdata"),
    *([(web_dist, "web")] if web_dist else []),
]
if os.environ.get("THINGPRISM_SIDECAR_RELEASED") == "true":  # main.py reads it
    mark = os.path.join(workpath, "released")
    with open(mark, "w") as file:
        file.write("This build was published as its version.\n")
    datas.append((mark, "."))
# Also what is found by its name at run time: the vendors in integrations/providers, and the helpers.
hiddenimports = [
    *collect_submodules("thingprism"),
    *collect_submodules("uvicorn"),
    *collect_submodules("websockets"),
    *collect_submodules("tzdata"),
]

a = Analysis(
    [os.path.join(SPECPATH, "main.py")],
    datas=datas,
    hiddenimports=hiddenimports,
    # The desktop app always uses SQLite.
    excludes=["tkinter", "psycopg", "psycopg_binary", "psycopg_c", "pytest"],
)
pyz = PYZ(a.pure)
# One folder and not one file: the server starts helpers of itself (`relay`, `screen`), which keep running when
# the app is closed. A single file unpacks itself into a folder that is deleted when the server ends, under
# the helpers it started.
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name=name,
    # Console mode keeps stdin, which the shell uses as a lifeline. The shell starts the sidecar
    # without a console window.
    console=True,
    upx=False,
    # Set for a signed macOS build (scripts/macos-signing.sh); everything in the folder is signed with it.
    codesign_identity=os.environ.get("APPLE_SIGNING_IDENTITY"),
    entitlements_file=os.environ.get("THINGPRISM_SIDECAR_ENTITLEMENTS"),
)
COLLECT(exe, a.binaries, a.datas, name=name, upx=False)
