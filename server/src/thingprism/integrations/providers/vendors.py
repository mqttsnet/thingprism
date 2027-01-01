"""The companies behind the providers: names, icons and the order they are listed in. Almost only data.

People think in vendors: one account at OpenAI, used in several of its programs. A provider names
its vendor; a new one is a line here.
"""

import re
from dataclasses import dataclass
from functools import cache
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
    models: str | None = None
    """How the names of its models begin, whoever offers them, as a pattern for ``maker_of``: a service that
    passes on requests has the models of many, and its list says only the names."""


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
            r"gpt|chatgpt|o[1-9]\b|codex|text-embedding|dall-e|whisper|sora|tts-1|davinci|babbage|omni-moder",
        ),
        Vendor(
            "anthropic",
            "Claude",
            "claude",
            20,
            "intl",
            "https://support.claude.com/en/articles/13133750-manage-members-on-team-and-enterprise-plans",
            r"claude",
        ),
        Vendor(
            "google",
            "Google",
            "google",
            30,
            "intl",
            "https://knowledge.workspace.google.com/admin/billing/assign-remove-and-reassign-licenses",
            r"gemini|gemma|imagen|veo\b|nano-banana|learnlm",
        ),
        Vendor("gemini_cli", "Gemini CLI", "gemini", 35, "intl"),
        Vendor("xai", "Grok", "grok", 40, "intl", models=r"grok"),
        Vendor(
            "github",
            "Copilot",
            "copilot",
            50,
            "intl",
            _GITHUB + "managing-access-to-github-copilot-in-your-organization/"
            "revoking-access-to-copilot-for-members-of-your-organization",
        ),
        Vendor("meta", "Muse", "muse", 60, "intl", models=r"muse|llama|meta-llama"),
        Vendor("opencode", "OpenCode", "opencode", 80, "intl"),
        Vendor("perplexity", "Perplexity", "perplexity", 90, "intl", models=r"sonar|pplx"),
        Vendor(
            "bytedance",
            "豆包",
            "doubao",
            110,
            "cn",
            models=r"doubao|seedance|seedream|seededit|seed-|skylark",
        ),
        Vendor(
            "alibaba",
            "通义千问",
            "qwen",
            120,
            "cn",
            models=r"qwen|qwq|qvq|wanx?\d|wanx|z-image|tongyi|gui-plus",
        ),
        Vendor("tencent", "腾讯元宝", "yuanbao", 130, "cn", models=r"hunyuan|hy-?\d"),
        Vendor("workbuddy", "WorkBuddy", "workbuddy", 135, "cn"),
        Vendor("moonshot", "Kimi", "kimi", 140, "cn", models=r"kimi|moonshot"),
        Vendor("deepseek", "DeepSeek", "deepseek", 150, "cn", models=r"deepseek"),
        Vendor(
            "zhipu", "智谱清言", "zhipu", 160, "cn", models=r"glm|chatglm|charglm|cogview|cogvideo|codegeex"
        ),
        Vendor("trae", "TRAE", "trae", 170, "cn"),
        Vendor("minimax", "MiniMax", "minimax", 180, "cn", models=r"minimax|abab|hailuo"),
        Vendor(
            "mistral",
            "Mistral",
            "mistral",
            210,
            "intl",
            models=r"(open-)?mi[sx]tral|ministral|magistral|codestral|devstral|pixtral|voxtral",
        ),
        Vendor("openrouter", "OpenRouter", "openrouter", 220, "intl"),
        Vendor("thingroute", "ThingRoute", "thingroute", 225, "intl"),
        Vendor("ollama", "Ollama", "ollama", 230, "intl"),
        Vendor("custom", "自定义", "custom", 240, "intl"),
    )
}


def vendor(vendor_id: str) -> Vendor:
    return VENDORS[vendor_id]


@cache
def _makers() -> list[tuple[re.Pattern[str], Vendor]]:
    # Behind the last slash too: ``meta-llama/Llama-4``, ``Pro/deepseek-ai/DeepSeek-V4``.
    return [(re.compile(rf"(?:^|/)(?:{v.models})", re.IGNORECASE), v) for v in VENDORS.values() if v.models]


def maker_of(model: str) -> Vendor | None:
    """Who made a model, by its name. ``None``: a company that is not in the list, or nobody can tell."""
    found = [(match.start(), vendor) for words, vendor in _makers() if (match := words.search(model))]
    return max(found, key=lambda each: each[0])[1] if found else None
