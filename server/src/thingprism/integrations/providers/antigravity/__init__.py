"""Antigravity by Google: the command line tool ``agy``.

From its documentation (antigravity.google/docs/cli): the sign-in is one per computer, in the system's
key store, shared with the app. No setting moves its data. So an account here is the sign-in the computer
has, used where it is, and there is one per computer. ``personal_only``: Google allows nobody else to use
an account, and no other software to use its sign-in.

It does not keep to a proxy: its own repository has the report, open since August 2026, that requests to
the models go out directly although ``HTTPS_PROXY`` is set (google-antigravity/antigravity-cli, issue 875).
An account with a proxy is therefore not started with it.
"""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .isolation import AntigravityIsolation
from .launch import AntigravityLaunch
from .quota import AntigravityQuota
from .toolkit import TOOLKIT
from .usage import AntigravityUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="antigravity",
        name="Antigravity",
        vendor_id="google",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        personal_only=True,
        login_methods=(LoginMethod.EXISTING,),
        order=30,
    ),
    cli=CliProgram(
        command="agy",
        folders=("~/.local/bin",),
        homepage="https://antigravity.google/docs/cli",
    ),
    isolation=AntigravityIsolation(),
    tells_identity=False,
    # Look again now and then: https://github.com/google-antigravity/antigravity-cli/issues/875
    keeps_to_proxy=False,
    launch=AntigravityLaunch(),
    opens_earlier=frozenset(
        {"-c", "--continue", "--conversation", "-r", "--resume", "conversations", "agentview"}
    ),
    quota=AntigravityQuota(),
    usage=AntigravityUsage(),
    hosts=("antigravity.google", "accounts.google.com"),
    toolkit=TOOLKIT,
)
