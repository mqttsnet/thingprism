"""GitHub Copilot in the terminal: ``copilot``.

From its documentation (docs.github.com/copilot, "Copilot CLI", December 2026):

- The sign-in goes into the system's key store, under one name for all accounts, and people change between
  them inside the tool. That a directory of its own (``COPILOT_HOME``) keeps to an account of its own is
  not documented, and without a sign-in the tool takes the one of ``gh``. So an account here is the sign-in
  the computer has, used where it is, and there is one per computer.
- ``copilot --resume=<id>`` takes up a session. What the files of one hold is documented for the SDK.

It is not started for an account with a proxy: no page documents that it keeps to one, and its own
repository has an open report of a part that does not (github/copilot-cli, issue 5245).

- What is left of the plan is ``account.getQuota`` of the server the SDK starts ("Usage and billing" of the
  SDK's documentation). No session is opened for it.

Not documented in a form that could be read, so not offered: who is signed in. Its tokens are read from the
files of its sessions.
"""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .conversations import CopilotConversations
from .isolation import CopilotIsolation
from .launch import CopilotLaunch
from .quota import CopilotQuota
from .toolkit import TOOLKIT
from .usage import CopilotUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="copilot",
        name="GitHub Copilot",
        vendor_id="github",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        login_methods=(LoginMethod.EXISTING,),
        order=50,
    ),
    cli=CliProgram(
        command="copilot",
        folders=("~/.local/bin",),
        install={
            "macos": ("npm", "install", "-g", "@github/copilot"),
            "linux": ("npm", "install", "-g", "@github/copilot"),
            "windows": ("npm", "install", "-g", "@github/copilot"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@github/copilot@latest"),
            "linux": ("npm", "install", "-g", "@github/copilot@latest"),
            "windows": ("npm", "install", "-g", "@github/copilot@latest"),
        },
        homepage="https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-copilot-cli",
    ),
    isolation=CopilotIsolation(),
    tells_identity=False,
    # Look again now and then: https://github.com/github/copilot-cli/issues/5245
    keeps_to_proxy=False,
    launch=CopilotLaunch(),
    conversations=CopilotConversations(),
    quota=CopilotQuota(),
    usage=CopilotUsage(),
    hosts=("github.com", "api.github.com", "api.githubcopilot.com"),
    toolkit=TOOLKIT,
)
