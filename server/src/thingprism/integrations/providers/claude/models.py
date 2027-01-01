"""Which model Claude Code asks for what (https://code.claude.com/docs/en/env-vars).

It asks by the name of a tier: the small one for titles and other work in the background, the others for a
subagent or a mode that names one. Without a variable a tier is a model of Anthropic's, which another
service does not know. So whoever names a model of another service gets it for all of them.
"""

MODEL = "ANTHROPIC_MODEL"
SMALL = "ANTHROPIC_DEFAULT_HAIKU_MODEL"
TIERS = ("ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL")
BESIDE = ("CLAUDE_CODE_SUBAGENT_MODEL", "CLAUDE_CODE_AUTO_MODE_MODEL", "CLAUDE_CODE_WEB_SEARCH_MODEL")
"""Follow the conversation's model when nothing is said, so they are only changed where something is."""
SMALL_BEFORE = "ANTHROPIC_SMALL_FAST_MODEL"
"""What ``SMALL`` was called, and older versions still read."""
ALL = (MODEL, SMALL, *TIERS, *BESIDE, SMALL_BEFORE)


def variables(model: str | None, small: str | None, there: frozenset[str] = frozenset()) -> dict[str, str]:
    """What to set. ``there``: names that have a value already. Without a model nothing is said of the tiers:
    the service knows Anthropic's names, or the user has set them."""
    chosen: dict[str, str] = {}
    if model:
        chosen = {MODEL: model, SMALL: model, **dict.fromkeys(TIERS, model)}
        chosen |= {name: model for name in (*BESIDE, SMALL_BEFORE) if name in there}
    if small:
        chosen[SMALL] = small
        if SMALL_BEFORE in there:
            chosen[SMALL_BEFORE] = small
    return chosen
