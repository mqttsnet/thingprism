"""DeepSeek Harness (``@deepseek-ai/dsh``): DeepSeek's official AI agent client and CLI."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
from .desktop import DESKTOP
from .isolation import DeepSeekDshIsolation
from .launch import DeepSeekDshLaunch
from .sign_in import DeepSeekDshSignIn
from .toolkit import TOOLKIT

PROVIDER = Provider(
    descriptor=Descriptor(
        id="deepseek_dsh",
        name="DeepSeek Harness",
        vendor_id="deepseek",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="deepseek",
        login_methods=(LoginMethod.APP, LoginMethod.API_KEY, LoginMethod.EXISTING),
        order=150,
    ),
    cli=CliProgram(
        command="dsh",
        folders=("~/.dsh/bin",),
        install={
            "macos": ("npm", "install", "-g", "@deepseek-ai/dsh"),
            "linux": ("npm", "install", "-g", "@deepseek-ai/dsh"),
            "windows": ("npm", "install", "-g", "@deepseek-ai/dsh"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@deepseek-ai/dsh@latest"),
            "linux": ("npm", "install", "-g", "@deepseek-ai/dsh@latest"),
            "windows": ("npm", "install", "-g", "@deepseek-ai/dsh@latest"),
        },
        homepage="https://www.deepseek.com/",
        api_switch=API_SWITCH,
    ),
    desktop=DESKTOP,
    isolation=DeepSeekDshIsolation(),
    tells_identity=False,
    sign_in=DeepSeekDshSignIn(),
    launch=DeepSeekDshLaunch(),
    hosts=("api.deepseek.com", "chat.deepseek.com", "www.deepseek.com"),
    toolkit=TOOLKIT,
)
