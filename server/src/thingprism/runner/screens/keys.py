"""What a program in a terminal gets for a named key or for pasted text.

Both depend on what the program has asked its terminal for, and only the screen process sees that: whether
it can tell pasted text from typed text, and which of two codes it wants for the arrow keys.
"""

import re
from typing import Literal, get_args

Key = Literal[
    "enter", "escape", "tab", "shift_tab", "backspace", "delete", "up", "down", "left", "right", "home",
    "end", "page_up", "page_down", "ctrl_c", "ctrl_d", "ctrl_l", "ctrl_r", "ctrl_u",
]  # fmt: skip
KEYS: tuple[Key, ...] = get_args(Key)

ARROWS = {"up": "A", "down": "B", "right": "C", "left": "D", "home": "H", "end": "F"}
PLAIN = {
    "enter": "\r", "escape": "\x1b", "tab": "\t", "shift_tab": "\x1b[Z", "backspace": "\x7f",
    "delete": "\x1b[3~", "page_up": "\x1b[5~", "page_down": "\x1b[6~", "ctrl_c": "\x03", "ctrl_d": "\x04",
    "ctrl_l": "\x0c", "ctrl_r": "\x12", "ctrl_u": "\x15",
}  # fmt: skip
MODE = re.compile(rb"\x1b\[\?([0-9;]+)([hl])")
NOT_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\x80-\x9f]")
"""Everything that is a command to the terminal or to the program. Line breaks and tabs stay."""


class Modes:
    """What the program has switched on, read from what it writes."""

    def __init__(self) -> None:
        self.pasting = False
        self.application_arrows = False
        self._rest = b""

    def saw(self, output: bytes) -> None:
        text = self._rest + output
        for match in MODE.finditer(text):
            on = match.group(2) == b"h"
            for number in match.group(1).split(b";"):
                if number == b"2004":
                    self.pasting = on
                elif number == b"1":
                    self.application_arrows = on
        # A command may be cut in two by the size of what was read.
        start = text.rfind(b"\x1b", -16)
        self._rest = text[start:] if start >= 0 and MODE.match(text, start) is None else b""

    def key(self, name: Key) -> bytes:
        if name in ARROWS:
            return f"\x1b{'O' if self.application_arrows else '['}{ARROWS[name]}".encode()
        return PLAIN[name].encode()

    def pasted(self, text: str) -> bytes:
        """As one piece where the program knows pasted text: a line break in it then sends nothing."""
        clean = NOT_TEXT.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
        if self.pasting:
            return f"\x1b[200~{clean}\x1b[201~".encode()
        return clean.replace("\n", "\r").encode()
