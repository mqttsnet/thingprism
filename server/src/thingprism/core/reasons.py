"""Every reason the server can give, by code: the Chinese text and the parameters in it.

A module registers its codes when it is imported and builds its reasons with ``reason``::

    register_reasons({"low_week": "本周额度剩 {left}%，低于 {limit}%"})
    ...
    reason("low_week", left=3, limit=5)

So the code, the text and the parameters cannot drift apart. The client translates ``code`` with
``params`` into the reader's language and falls back to ``text``; ``contracts/reasons.json`` lists all
of them for its tests. A text is one whole sentence: nothing is put together from pieces, because
pieces cannot be translated.
"""

import re
from collections.abc import Mapping

from .schemas import Reason

_PARAMETER = re.compile(r"\{(\w+)\}")
_texts: dict[str, str] = {}
_english: dict[str, str] = {}


def register_reasons(texts: Mapping[str, str | tuple[str, str]]) -> None:
    """Add codes with their Chinese text, or ``(Chinese, English)`` for what the server itself sends in
    the reader's language (mail). The same code may be registered twice only with the same text: two
    meanings under one code would be translated as one."""
    for code, given in texts.items():
        text, english = given if isinstance(given, tuple) else (given, None)
        if _texts.setdefault(code, text) != text:
            raise ValueError(f"reason {code!r} is registered with another text: {_texts[code]!r}")
        if english is not None:
            if parameters(english) != parameters(text):
                raise ValueError(f"reason {code!r}: both languages must have the same parameters")
            _english[code] = english


def reason(code: str, **params: str | int) -> Reason:
    text = _texts.get(code)
    if text is None:
        raise KeyError(f"reason {code!r} is not registered (core.reasons.register_reasons)")
    wanted = set(parameters(text))
    if wanted != params.keys():
        raise TypeError(f"reason {code!r} takes {sorted(wanted)}, got {sorted(params)}")
    return Reason(code=code, text=text.format(**params)[:300], params=params)


def in_language(given: Reason, language: str) -> str:
    """The sentence in the reader's language, for what does not pass through the web app. A reason stored
    by an older version may lack a parameter or its code may be gone: then it stays as it was written."""
    template = _english.get(given.code) if language == "en" else None
    template = template or _texts.get(given.code)
    try:
        return template.format(**given.params) if template else given.text
    except KeyError:
        return given.text


def registered() -> dict[str, str]:
    """Code -> Chinese text with ``{parameters}``."""
    return dict(sorted(_texts.items()))


def parameters(text: str) -> list[str]:
    return sorted(set(_PARAMETER.findall(text)))
