"""Codex by OpenAI: the command line tool and the desktop app."""

from ..base import (
    CliProgram,
    Descriptor,
    DesktopProgram,
    LoginMethod,
    Movable,
    Provider,
    ProviderKind,
    StoreApp,
    Use,
)
from .config_switch import API_SWITCH
from .conversations import CodexConversations
from .isolation import CodexIsolation
from .launch import CodexLaunch
from .moving import CodexMoving
from .quota import CodexQuota
from .resets import use_reset
from .sign_in import CodexSignIn
from .toolkit import TOOLKIT
from .usage import CodexUsage

PROVIDER = Provider(
    descriptor=Descriptor(
        id="codex",
        name="Codex",
        vendor_id="openai",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        login_methods=(
            LoginMethod.BROWSER,
            LoginMethod.LINK,
            LoginMethod.DEVICE_CODE,
            LoginMethod.API_KEY,
            LoginMethod.EXISTING,
        ),
        order=10,
    ),
    cli=CliProgram(
        command="codex",
        says="codex",
        install={
            "macos": ("npm", "install", "-g", "@openai/codex"),
            "linux": ("npm", "install", "-g", "@openai/codex"),
            "windows": ("npm", "install", "-g", "@openai/codex"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@openai/codex@latest"),
            "linux": ("npm", "install", "-g", "@openai/codex@latest"),
            "windows": ("npm", "install", "-g", "@openai/codex@latest"),
        },
        homepage="https://github.com/openai/codex",
        api_switch=API_SWITCH,
    ),
    desktop=DesktopProgram(
        # OpenAI renamed the app in 2026. The older app for chats only is called ChatGPT as well.
        name="ChatGPT",
        macos=("ChatGPT.app", "Codex.app"),
        macos_ids={"ChatGPT.app": "com.openai.codex"},
        windows=("Codex\\Codex.exe",),
        # The only one OpenAI offers for Windows: https://learn.chatgpt.com/docs/windows/windows-app
        # How to start it is written and was tried with another app of the Store, not with this one. Until
        # then it is only recognised. It is opened with ``("app\\ChatGPT.exe", "app\\Codex.exe")`` here.
        windows_store=StoreApp("OpenAI.Codex"),
        default_data={
            "macos": "~/Library/Application Support/Codex",
            "windows": "%APPDATA%\\Codex",
        },
        bundled_cli={
            "macos": ("Contents/Resources/codex-cli/bin/codex", "Contents/Resources/codex"),
            "windows": "resources\\codex.exe",
        },
        # Its settings are in the shared directory; of the window data only what is known to hold
        # neither cookies nor ids is taken along.
        copyable=("window-state.json", "Dictionaries"),
    ),
    isolation=CodexIsolation(),
    sign_in=CodexSignIn(),
    movable=Movable(files=("auth.json",)),
    launch=CodexLaunch(),
    conversations=CodexConversations(),
    carried=CodexMoving(),
    opens_earlier=frozenset({"resume", "fork", "--last"}),
    quota=CodexQuota(),
    use_reset=use_reset,
    usage=CodexUsage(),
    hosts=("auth.openai.com", "chatgpt.com", "api.openai.com"),
    toolkit=TOOLKIT,
)
