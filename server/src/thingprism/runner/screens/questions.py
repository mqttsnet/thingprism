"""What a program asks its terminal. Some wait for the answer before they start, and nobody may be there to
give it: a window on another computer runs before anybody looks at it. So the terminal answers itself, once,
when the question comes. Viewers never see one, or each of their terminals would answer as well, and again
whenever the screen is shown anew.
"""

import re

_QUESTION = re.compile(
    rb"\x1b\[(?:\??[56]n|>?0?c|>0?q|\?u|\?(\d{1,5})\$p)"  # position, kind, version, keyboard, modes
    rb"|\x1b\](?:4;\d{1,3}|1[0-2]);\?(?:\x07|\x1b\\)"  # colours
)
_BEGUN = re.compile(rb"\x1b(?:\[[>?]?\d{0,5}\$?|\][\d;]{0,6}\??\x1b?)?\Z")
"""A question may come in two parts: the possible beginning of one is held back until the rest is here."""


def _answer(question: bytes, mode: bytes | None) -> bytes:
    if mode is not None:
        return b"\x1b[?" + mode + b";0$y"  # not known
    if question.endswith(b"5n"):
        return b"\x1b[0n"  # well
    if question.endswith(b"6n"):
        # Where the cursor is only a whole terminal could tell. Programs ask at their start, and there it
        # is at the top.
        return b"\x1b[?1;1R" if b"?" in question else b"\x1b[1;1R"
    if question.endswith(b"c"):
        return b"\x1b[>0;0;0c" if b">" in question else b"\x1b[?1;2c"  # a VT100, as many say
    # The colours are those of whoever looks, and may differ. The rest means "no" when it is not answered.
    # Programs go on after a moment, or with the answer to what they asked together with it.
    return b""


class Questions:
    def __init__(self) -> None:
        self._held = b""

    def take(self, data: bytes) -> tuple[bytes, bytes]:
        """What the program wrote -> what is to be shown, and what is to be typed as the answer."""
        data, answers = self._held + data, b""

        def asked(found: "re.Match[bytes]") -> bytes:
            nonlocal answers
            answers += _answer(found.group(0), found.group(1))
            return b""

        shown = _QUESTION.sub(asked, data)
        begun = _BEGUN.search(shown)
        self._held = begun.group(0) if begun else b""
        return shown[: len(shown) - len(self._held)], answers

    def rest(self) -> bytes:
        """At the end: it was not a question after all."""
        held, self._held = self._held, b""
        return held
