"""Kimi Code by Moonshot AI: the command line tool ``kimi``.

From its documentation (www.kimi.com/code/docs, December 2026):

- ``KIMI_CODE_HOME`` moves everything it keeps, the sign-in included. So an account is a directory.
- ``kimi login`` signs in with a code, ``kimi --session <id>`` takes up a conversation, and what is left of
  the plan is asked of its own local server (``kimi web --json``). The page about that server is offline
  now, so it is asked only when a person wants to know.

Not documented, so not offered: who is signed in (only that somebody is), whether a running window works or
waits, and going on with a conversation as another account. Its tokens are read from the files it writes for
every conversation.
"""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
from .conversations import KimiConversations
from .desktop import DESKTOP
from .isolation import KimiIsolation
from .launch import KimiLaunch
from .moving import KimiMoving
from .quota import KimiQuota
from .sign_in import KimiSignIn
from .toolkit import TOOLKIT
from .usage import KimiUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="kimi_code",
        name="Kimi Code",
        vendor_id="moonshot",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="kimi",
        login_methods=(LoginMethod.DEVICE_CODE, LoginMethod.EXISTING),
        order=140,
    ),
    cli=CliProgram(
        command="kimi",
        install={
            "macos": ("npm", "install", "-g", "@moonshot-ai/kimi-code"),
            "linux": ("npm", "install", "-g", "@moonshot-ai/kimi-code"),
            "windows": ("npm", "install", "-g", "@moonshot-ai/kimi-code"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@moonshot-ai/kimi-code@latest"),
            "linux": ("npm", "install", "-g", "@moonshot-ai/kimi-code@latest"),
            "windows": ("npm", "install", "-g", "@moonshot-ai/kimi-code@latest"),
        },
        homepage="https://www.kimi.com/code/docs",
        api_switch=API_SWITCH,
    ),
    desktop=DESKTOP,
    isolation=KimiIsolation(),
    tells_identity=False,
    sign_in=KimiSignIn(),
    launch=KimiLaunch(),
    opens_earlier=frozenset(
        {
            "--session",
            "-S",
            "--resume",
            "-r",
            "--continue",
            "-c",
            "export",
            "vis",
            "import-sessions",
            "migrate",
        }
    ),
    conversations=KimiConversations(),
    carried=KimiMoving(),
    quota=KimiQuota(),
    usage=KimiUsage(),
    hosts=("www.kimi.com", "auth.kimi.com", "api.kimi.com"),
    toolkit=TOOLKIT,
)
