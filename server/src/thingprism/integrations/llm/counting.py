"""Tokens as the protocols report them, in our classes. Only what a service says is counted;
an answer without numbers has none, and nothing is estimated."""

from typing import Any

from thingprism.core.schemas import TokenCount

from .shapes import mapping, number


def chat_usage(usage: dict[str, Any]) -> TokenCount | None:
    """OpenAI's way: the prompt includes what came from the cache, the completion the reasoning."""
    details = mapping(usage.get("prompt_tokens_details"))
    return inclusive(
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        read=details.get("cached_tokens"),
        written=details.get("cache_write_tokens"),
        reasoning=mapping(usage.get("completion_tokens_details")).get("reasoning_tokens"),
    )


def responses_usage(usage: dict[str, Any]) -> TokenCount | None:
    details = mapping(usage.get("input_tokens_details"))
    return inclusive(
        usage.get("input_tokens"),
        usage.get("output_tokens"),
        read=details.get("cached_tokens"),
        written=details.get("cache_write_tokens"),
        reasoning=mapping(usage.get("output_tokens_details")).get("reasoning_tokens"),
    )


def messages_usage(usage: dict[str, Any]) -> TokenCount | None:
    """Anthropic's way: the input leaves out what was read from or written to the cache."""
    asked, answered = number(usage.get("input_tokens")), number(usage.get("output_tokens"))
    if asked is None or answered is None:
        return None
    return TokenCount.of(
        input=max(asked, 0),
        cache_read=_count(usage.get("cache_read_input_tokens")),
        cache_write=_count(usage.get("cache_creation_input_tokens")),
        output=max(answered, 0),
        reasoning=_part(mapping(usage.get("output_tokens_details")).get("thinking_tokens"), answered),
    )


def generate_usage(usage: dict[str, Any]) -> TokenCount | None:
    """Google's way: the prompt includes what came from the cache, the thinking stands beside the answer.
    A number that is nothing is left out."""
    thought = _count(usage.get("thoughtsTokenCount"))
    asked = number(usage.get("promptTokenCount"))
    return inclusive(
        None if asked is None else asked + _count(usage.get("toolUsePromptTokenCount")),
        _count(usage.get("candidatesTokenCount")) + thought,
        read=usage.get("cachedContentTokenCount"),
        reasoning=thought or None,
    )


def inclusive(
    asked: Any, answered: Any, *, read: Any = None, written: Any = None, reasoning: Any = None
) -> TokenCount | None:
    """A count whose input includes the cached parts."""
    asked, answered = number(asked), number(answered)
    if asked is None or answered is None:
        return None
    whole = max(asked, 0)
    from_cache = min(_count(read), whole)
    to_cache = min(_count(written), whole - from_cache)
    return TokenCount.of(
        input=whole - from_cache - to_cache,
        cache_read=from_cache,
        cache_write=to_cache,
        output=max(answered, 0),
        reasoning=_part(reasoning, answered),
    )


def _count(value: Any) -> int:
    return max(number(value) or 0, 0)


def _part(value: Any, whole: int) -> int | None:
    found = number(value)
    return None if found is None else min(max(found, 0), max(whole, 0))
