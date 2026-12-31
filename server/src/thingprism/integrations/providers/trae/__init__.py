"""TRAE by ByteDance: AI IDE desktop client and CLI launcher."""

from ..base import CliProgram, Descriptor, LoginMethod, Provider, ProviderKind, Use
from .desktop import DESKTOP
from .isolation import TraeIsolation
from .launch import TraeLaunch
from .toolkit import TOOLKIT

PROVIDER = Provider(
    descriptor=Descriptor(
        id="trae",
        name="TRAE",
        vendor_id="trae",
        kind=ProviderKind.TOOL,
        use=Use.WORK,
        icon="trae",
        login_methods=(LoginMethod.EXISTING,),
        order=170,
    ),
    cli=CliProgram(
        command="trae",
        folders=("~/.trae/bin", "/Applications/TRAE.app/Contents/Resources/app/bin"),
        homepage="https://www.trae.ai",
    ),
    desktop=DESKTOP,
    isolation=TraeIsolation(),
    tells_identity=False,
    launch=TraeLaunch(),
    hosts=("trae.ai", "trae.cn", "www.trae.ai", "www.trae.cn"),
    toolkit=TOOLKIT,
)
