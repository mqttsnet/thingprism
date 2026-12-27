"""Shapes that several modules use in their answers."""

from typing import Self

from pydantic import BaseModel, Field


class Reason(BaseModel):
    """Why something is as it is: a state, a choice, a refusal.

    ``code`` is stable snake_case English: the client translates it with ``params``, or acts on it.
    ``text`` is the same as a short Chinese sentence, for a client that does not know the code. None of
    them ever holds a secret. Build one with ``core.reasons.reason``, which knows every code's text.
    """

    code: str = Field(max_length=48)
    text: str = Field(max_length=300)
    params: dict[str, str | int] = Field(default_factory=dict)


class TokenCount(BaseModel):
    """Tokens as a provider reported them, in classes that do not overlap (only ``reasoning`` is a part
    of ``output``). Each provider's own way of counting is translated into this once, in its folder."""

    input: int = Field(default=0, ge=0)
    """Read anew, not from the cache."""
    cache_read: int = Field(default=0, ge=0)
    cache_write: int = Field(default=0, ge=0)
    output: int = Field(default=0, ge=0)
    """Everything written, reasoning included."""
    reasoning: int | None = Field(default=None, ge=0)
    """The part of ``output`` spent on reasoning; ``None`` when the provider does not say."""
    total: int = Field(default=0, ge=0)
    """``input + cache_read + cache_write + output``."""

    @classmethod
    def of(
        cls,
        *,
        input: int = 0,
        cache_read: int = 0,
        cache_write: int = 0,
        output: int = 0,
        reasoning: int | None = None,
    ) -> Self:
        """The count with its total worked out."""
        return cls(
            input=input,
            cache_read=cache_read,
            cache_write=cache_write,
            output=output,
            reasoning=reasoning,
            total=input + cache_read + cache_write + output,
        )
