"""The companies behind the providers: names, icons and the order they are listed in. Data only.

People think in vendors: one account at OpenAI, used in several of its programs. A provider names
its vendor; a new one is a line here.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class Vendor:
    id: str
    name: str
    icon: str
    order: int
    region: Literal["intl", "cn"]
    admin_url: str | None = None
    """How an administrator takes a seat away from somebody: the vendor's own instructions, which stay right
    when a menu moves. Looked up in December 2026."""


_GITHUB = "https://docs.github.com/copilot/managing-copilot/managing-github-copilot-in-your-organization/"
VENDORS = {
    v.id: v
    for v in (
        Vendor(
            "openai",
            "OpenAI",
            "openai",
            10,
            "intl",
            "https://help.openai.com/en/articles/"
            "8542216-managing-members-seat-types-and-roles-in-chatgpt-business",
        ),
        Vendor(
            "anthropic",
            "Claude",
            "claude",
            20,
            "intl",
            "https://support.claude.com/en/articles/13133750-manage-members-on-team-and-enterprise-plans",
        ),
        Vendor(
            "google",
            "Google",
            "google",
            30,
            "intl",
            "https://knowledge.workspace.google.com/admin/billing/assign-remove-and-reassign-licenses",
        ),
        Vendor("gemini_cli", "Gemini CLI", "gemini", 35, "intl"),
        Vendor("xai", "Grok", "grok", 40, "intl"),
        Vendor(
            "github",
            "Copilot",
            "copilot",
            50,
            "intl",
            _GITHUB + "managing-access-to-github-copilot-in-your-organization/"
            "revoking-access-to-copilot-for-members-of-your-organization",
        ),
        Vendor("meta", "Muse", "muse", 60, "intl"),
        Vendor("opencode", "OpenCode", "opencode", 80, "intl"),
        Vendor("perplexity", "Perplexity", "perplexity", 90, "intl"),
        Vendor("bytedance", "豆包", "doubao", 110, "cn"),
        Vendor("alibaba", "通义千问", "qwen", 120, "cn"),
        Vendor("tencent", "腾讯元宝", "yuanbao", 130, "cn"),
        Vendor("workbuddy", "WorkBuddy", "workbuddy", 135, "cn"),
        Vendor("moonshot", "Kimi", "kimi", 140, "cn"),
        Vendor("deepseek", "DeepSeek", "deepseek", 150, "cn"),
        Vendor("zhipu", "智谱清言", "zhipu", 160, "cn"),
        Vendor("trae", "TRAE", "trae", 170, "cn"),
        Vendor("minimax", "MiniMax", "minimax", 180, "cn"),
        Vendor("mistral", "Mistral", "mistral", 210, "intl"),
        Vendor("openrouter", "OpenRouter", "openrouter", 220, "intl"),
        Vendor("thingroute", "ThingRoute", "thingroute", 225, "intl"),
        Vendor("ollama", "Ollama", "ollama", 230, "intl"),
        Vendor("custom", "自定义", "custom", 240, "intl"),
    )
}


def vendor(vendor_id: str) -> Vendor:
    return VENDORS[vendor_id]
