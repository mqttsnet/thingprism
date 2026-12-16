"""Platform adapters: fill in each platform's own publishing page in the account's browser.

``adapter(platform, origins)`` returns the adapter; ``origins`` points a platform at a stand-in
site for tests (``tools/mock-platforms``).
"""

from .adapter import Adapter, LoginState
from .base import (
    READY,
    Challenge,
    Handoff,
    Hooks,
    LoginRequired,
    Outcome,
    PageChanged,
    PostInput,
    Receipt,
    SetupIssue,
    Superseded,
)
from .video import Douyin, Kuaishou
from .xianyu import Xianyu
from .xiaohongshu import Xiaohongshu

ADAPTERS: dict[str, type[Adapter]] = {a.platform: a for a in (Douyin, Kuaishou, Xiaohongshu, Xianyu)}


def adapter(platform: str, origins: dict[str, str] | None = None) -> Adapter:
    try:
        cls = ADAPTERS[platform]
    except KeyError:
        raise SetupIssue(f"不支持的平台：{platform}") from None
    return cls((origins or {}).get(platform))


__all__ = [
    "ADAPTERS",
    "READY",
    "Adapter",
    "Challenge",
    "Handoff",
    "Hooks",
    "LoginRequired",
    "LoginState",
    "Outcome",
    "PageChanged",
    "PostInput",
    "Receipt",
    "SetupIssue",
    "Superseded",
    "adapter",
]
