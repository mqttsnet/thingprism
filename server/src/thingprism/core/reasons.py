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


def word(code: str) -> str:
    """For a value of a sentence that has to be translated itself, such as what the server is called while
    nobody has named it. It is sent as ``@code``, and every reader sees it in their language."""
    if code not in _texts:
        raise KeyError(f"reason {code!r} is not registered (core.reasons.register_reasons)")
    return f"@{code}"


def _in_words(value: str, texts: Mapping[str, str]) -> str:
    """A value with its ``@code`` as the text, also at the end of a name (``Codex · @this_server``). Anything
    else stays: a name may begin with @."""
    before, at, code = value.rpartition("@")
    ours = at and (not before or before.endswith(" · ")) and code in texts
    return before + texts[code] if ours else value


def _said(params: Mapping[str, str | int], texts: Mapping[str, str]) -> dict[str, str | int]:
    return {name: _in_words(v, texts) if isinstance(v, str) else v for name, v in params.items()}


def name_in(value: str, language: str) -> str:
    """A name for a reader outside of the web app, such as in a table that is taken away."""
    return _in_words(value, {**_texts, **_english} if language == "en" else _texts)


def reason(code: str, **params: str | int) -> Reason:
    text = _texts.get(code)
    if text is None:
        raise KeyError(f"reason {code!r} is not registered (core.reasons.register_reasons)")
    wanted = set(parameters(text))
    if wanted != params.keys():
        raise TypeError(f"reason {code!r} takes {sorted(wanted)}, got {sorted(params)}")
    return Reason(code=code, text=text.format(**_said(params, _texts))[:300], params=params)


def in_language(given: Reason, language: str) -> str:
    """The sentence in the reader's language, for what does not pass through the web app. A reason stored
    by an older version may lack a parameter or its code may be gone: then it stays as it was written."""
    template = _english.get(given.code) if language == "en" else None
    template = template or _texts.get(given.code)
    words = {**_texts, **_english} if language == "en" else _texts
    try:
        return template.format(**_said(given.params, words)) if template else given.text
    except KeyError:
        return given.text


def registered() -> dict[str, str]:
    """Code -> Chinese text with ``{parameters}``."""
    return dict(sorted(_texts.items()))


def parameters(text: str) -> list[str]:
    return sorted(set(_PARAMETER.findall(text)))
