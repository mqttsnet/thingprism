"""Gemini CLI by Google: the official command line tool ``gemini``."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .config_switch import API_SWITCH
from .isolation import GeminiIsolation
from .launch import GeminiLaunch
from .sign_in import GeminiSignIn
from .toolkit import TOOLKIT

PROVIDER = Provider(
    descriptor=Descriptor(
        id="gemini",
        name="Gemini CLI",
        vendor_id="gemini_cli",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="gemini",
        login_methods=(LoginMethod.APP, LoginMethod.API_KEY, LoginMethod.EXISTING),
        order=35,
    ),
    cli=CliProgram(
        command="gemini",
        folders=("~/.local/bin",),
        install={
            "macos": ("npm", "install", "-g", "@google/gemini-cli"),
            "linux": ("npm", "install", "-g", "@google/gemini-cli"),
            "windows": ("npm", "install", "-g", "@google/gemini-cli"),
        },
        upgrade={
            "macos": ("npm", "install", "-g", "@google/gemini-cli@latest"),
            "linux": ("npm", "install", "-g", "@google/gemini-cli@latest"),
            "windows": ("npm", "install", "-g", "@google/gemini-cli@latest"),
        },
        homepage="https://github.com/google-gemini/gemini-cli",
        api_switch=API_SWITCH,
    ),
    isolation=GeminiIsolation(),
    tells_identity=False,
    sign_in=GeminiSignIn(),
    launch=GeminiLaunch(),
    hosts=("generativelanguage.googleapis.com", "accounts.google.com"),
    toolkit=TOOLKIT,
)
