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


VENDORS = {
    v.id: v
    for v in (
        Vendor("openai", "OpenAI", "openai", 10, "intl"),
        Vendor("anthropic", "Claude", "claude", 20, "intl"),
        Vendor("google", "Google", "google", 30, "intl"),
        Vendor("xai", "Grok", "grok", 40, "intl"),
        Vendor("github", "Copilot", "copilot", 50, "intl"),
        Vendor("meta", "Muse", "muse", 60, "intl"),
        Vendor("cursor", "Cursor", "cursor", 70, "intl"),
        Vendor("opencode", "OpenCode", "opencode", 80, "intl"),
        Vendor("perplexity", "Perplexity", "perplexity", 90, "intl"),
        Vendor("bytedance", "豆包", "doubao", 110, "cn"),
        Vendor("alibaba", "千问", "qwen", 120, "cn"),
        Vendor("tencent", "腾讯", "tencent", 130, "cn"),
        Vendor("moonshot", "Kimi", "kimi", 140, "cn"),
        Vendor("deepseek", "DeepSeek", "deepseek", 150, "cn"),
        Vendor("zhipu", "智谱", "zhipu", 160, "cn"),
        Vendor("trae", "TRAE", "trae", 170, "cn"),
        Vendor("minimax", "MiniMax", "minimax", 180, "cn"),
        Vendor("mistral", "Mistral", "mistral", 210, "intl"),
        Vendor("openrouter", "OpenRouter", "openrouter", 220, "intl"),
        Vendor("ollama", "Ollama", "ollama", 230, "intl"),
        Vendor("custom", "自定义", "custom", 240, "intl"),
    )
}


def vendor(vendor_id: str) -> Vendor:
    return VENDORS[vendor_id]
