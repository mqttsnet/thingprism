"""The screen of a window, seen and used from somewhere else.

It passes through and is stored nowhere, neither here nor in a log.
"""

from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from thingprism.runner.screens.keys import Key


class ScreenInput(BaseModel):
    """``POST /instances/{id}/screen/input``: exactly one of the three."""

    text: str | None = Field(default=None, min_length=1, max_length=20_000)
    """Goes in as pasted: where the program can tell, a line break in it sends nothing by itself."""
    key: Key | None = None
    raw: str | None = Field(default=None, min_length=1, max_length=20_000)
    """What a terminal in the page (xterm.js) makes of what is typed, passed on as it is."""

    @model_validator(mode="after")
    def _one(self) -> Self:
        if [self.text, self.key, self.raw].count(None) != 2:
            raise ValueError("text, a key or raw")
        return self


class ScreenSize(BaseModel):
    """``POST /instances/{id}/screen/size``. It is the size for everybody who looks: the last one counts."""

    cols: int = Field(ge=20, le=500)
    rows: int = Field(ge=5, le=300)


class ScreenEvent(BaseModel):
    """``GET /instances/{id}/screen``: server-sent events, ``data:`` holds one of these.

    ``size`` and ``clear`` come first, then ``output`` with everything there is to see, then what is new.
    After ``ended`` the stream closes. A connection that breaks is simply opened again."""

    kind: Literal["size", "clear", "output", "ended"]
    cols: int | None = None
    rows: int | None = None
    data: str | None = None
    """For ``output``: bytes for the terminal, in base64. A character may be split between two events."""


class LastWords(BaseModel):
    text: str | None
    """The last lines a program wrote that ended right at its start. None: there are none, or no more."""
