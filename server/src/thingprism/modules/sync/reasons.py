"""Why something of the synced list is not as it should be."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "sync_key_needed": (
            "从另一台电脑同步来的，在这台上还没有填 API Key",
            "It came from another computer and has no API key here yet",
        ),
    }
)
register_hints({"sync_key_needed": ("填上它的 API Key", "relogin")})
