"""Claude Code by Anthropic: the command line tool, and Claude's desktop app (not offered yet)."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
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
    cli=CliProgram(
        command="claude",
        folders=("~/.claude/local", "~/.claude/bin"),
        says="claude",
        install={
            "macos": ("npm", "install", "-g", "@anthropic-ai/claude-code"),
            "linux": ("npm", "install", "-g", "@anthropic-ai/claude-code"),
            "windows": ("npm", "install", "-g", "@anthropic-ai/claude-code"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@anthropic-ai/claude-code@latest"),
            "linux": ("npm", "install", "-g", "@anthropic-ai/claude-code@latest"),
            "windows": ("npm", "install", "-g", "@anthropic-ai/claude-code@latest"),
        },
        homepage="https://docs.anthropic.com/en/docs/claude-code/overview",
        api_switch=API_SWITCH,
    ),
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
