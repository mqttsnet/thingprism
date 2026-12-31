"""WorkBuddy (Tencent AI Workbench & CodeBuddy Code CLI)."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
from .desktop import DESKTOP
from .isolation import WorkBuddyIsolation
from .launch import WorkBuddyLaunch
from .toolkit import TOOLKIT

PROVIDER = Provider(
    descriptor=Descriptor(
        id="workbuddy",
        name="WorkBuddy",
        vendor_id="workbuddy",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="workbuddy",
        login_methods=(LoginMethod.APP, LoginMethod.EXISTING),
        order=135,
    ),
    cli=CliProgram(
        command="codebuddy",
        folders=("~/.codebuddy/bin", "~/.workbuddy/bin"),
        install={
            "macos": ("npm", "install", "-g", "@tencent-ai/codebuddy-code"),
            "linux": ("npm", "install", "-g", "@tencent-ai/codebuddy-code"),
            "windows": ("npm", "install", "-g", "@tencent-ai/codebuddy-code"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@tencent-ai/codebuddy-code@latest"),
            "linux": ("npm", "install", "-g", "@tencent-ai/codebuddy-code@latest"),
            "windows": ("npm", "install", "-g", "@tencent-ai/codebuddy-code@latest"),
        },
        homepage="https://workbuddy.ai",
        api_switch=API_SWITCH,
    ),
    desktop=DESKTOP,
    isolation=WorkBuddyIsolation(),
    tells_identity=False,
    launch=WorkBuddyLaunch(),
    hosts=("workbuddy.ai", "codebuddy.ai", "www.codebuddy.cn"),
    toolkit=TOOLKIT,
)
