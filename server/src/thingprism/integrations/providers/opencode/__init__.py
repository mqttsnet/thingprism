"""OpenCode, version 2: an open source agent for the terminal that works with the models of many vendors.

From its documentation (opencode.ai/docs, December 2026):

- Sign-ins and conversations are in one database, and ``XDG_DATA_HOME`` moves the folder it is in. So an
  account here is a set of sign-ins, whatever vendors they are for.
- Windows usually share one server in the background, which would answer with the sign-ins it was started
  with. ``--standalone`` gives a window a server of its own.
- People sign in inside the window, with ``/connect``.

Not documented, so not offered: who is signed in, what is left of a plan, and taking up a conversation in the
full window (only the small one has an option for it). Its tokens are read from its database, which holds the
sign-ins as well: only the tables of conversations are asked.
"""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
from .desktop import DESKTOP
from .isolation import OpenCodeIsolation
from .launch import OpenCodeLaunch
from .toolkit import TOOLKIT
from .usage import OpenCodeUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="opencode",
        name="OpenCode",
        vendor_id="opencode",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        login_methods=(LoginMethod.APP, LoginMethod.EXISTING),
        order=80,
    ),
    cli=CliProgram(
        command="opencode",
        folders=("~/.opencode/bin",),
        install={
            "macos": ("npm", "install", "-g", "@opencode/cli"),
            "linux": ("npm", "install", "-g", "@opencode/cli"),
            "windows": ("npm", "install", "-g", "@opencode/cli"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@opencode/cli@latest"),
            "linux": ("npm", "install", "-g", "@opencode/cli@latest"),
            "windows": ("npm", "install", "-g", "@opencode/cli@latest"),
        },
        package_before="opencode-ai",  # up to version 1
        homepage="https://opencode.ai/docs",
        api_switch=API_SWITCH,
    ),
    desktop=DESKTOP,
    isolation=OpenCodeIsolation(),
    tells_identity=False,
    launch=OpenCodeLaunch(),
    opens_earlier=frozenset(
        {
            "--session",
            "-s",
            "--continue",
            "-c",
            "--fork",
            "run",
            "mini",
            "attach",
            "session",
            "export",
            "import",
            "--server",
        }
    ),
    usage=OpenCodeUsage(),
    hosts=("opencode.ai",),
    toolkit=TOOLKIT,
)
