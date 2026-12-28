"""Claude Code by Anthropic: the command line tool, and Claude's desktop app (not offered yet)."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .conversations import ClaudeConversations
from .desktop import DESKTOP
from .isolation import ClaudeIsolation
from .launch import ClaudeLaunch
from .moving import ClaudeMoving
from .quota import ClaudeQuota
from .sign_in import ClaudeSignIn
from .toolkit import TOOLKIT
from .usage import ClaudeUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="claude",
        name="Claude Code",
        vendor_id="anthropic",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        login_methods=(LoginMethod.BROWSER, LoginMethod.LINK, LoginMethod.API_KEY, LoginMethod.EXISTING),
        order=20,
    ),
    cli=CliProgram(command="claude", folders=("~/.claude/local", "~/.claude/bin"), says="claude"),
    desktop=DESKTOP,
    isolation=ClaudeIsolation(),
    sign_in=ClaudeSignIn(),
    launch=ClaudeLaunch(),
    conversations=ClaudeConversations(),
    carried=ClaudeMoving(),
    opens_earlier=frozenset({"--continue", "-c", "--resume", "-r", "--from-pr", "--teleport"}),
    quota=ClaudeQuota(),
    usage=ClaudeUsage(),
    hosts=("claude.ai", "api.anthropic.com", "platform.claude.com"),
    toolkit=TOOLKIT,
)
