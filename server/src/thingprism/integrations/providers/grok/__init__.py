"""Grok Build by xAI: the command line tool ``grok``.

From its documentation (docs.grok.com/build and the user guide in xai-org/grok-build, December 2026):

- ``GROK_HOME`` moves everything it keeps, the sign-in included. So an account is a directory.
- ``grok login --device-auth`` signs in with a code, ``XAI_API_KEY`` is an API key.
- It keeps to ``HTTPS_PROXY``.

``grok login`` without the code opens the browser of the computer by itself, past the account's proxy and
beside its own window, so it is not offered: with the code people choose where the page opens.

Not documented, so not offered: who is signed in (only that somebody is), what is left of the plan outside a
conversation, how conversations and their tokens are listed, and whether a sign-in may be moved.
"""

from ..base import CliProgram, Descriptor, LoginMethod, Movable, Provider, ProviderKind, Use
from .desktop import DESKTOP
from .isolation import GrokIsolation
from .launch import GrokLaunch
from .moving import GrokMoving
from .quota import GrokQuota
from .sign_in import GrokSignIn
from .toolkit import TOOLKIT
from .usage import GrokUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="grok",
        name="Grok Build",
        vendor_id="xai",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="grok",
        login_methods=(LoginMethod.DEVICE_CODE, LoginMethod.API_KEY, LoginMethod.EXISTING),
        order=40,
    ),
    cli=CliProgram(
        command="grok",
        folders=("~/.grok/bin",),
        version_args=("version",),
        homepage="https://docs.grok.com/build",
    ),
    desktop=DESKTOP,
    isolation=GrokIsolation(),
    tells_identity=False,
    sign_in=GrokSignIn(),
    movable=Movable(files=("auth.json",)),
    launch=GrokLaunch(),
    carried=GrokMoving(),
    opens_earlier=frozenset(
        {"-r", "--resume", "-c", "--continue", "--fork-session", "-s", "--session-id", "sessions", "export"}
    ),
    quota=GrokQuota(),
    usage=GrokUsage(),
    hosts=("auth.x.ai", "cli-chat-proxy.grok.com", "api.x.ai"),
    toolkit=TOOLKIT,
)
