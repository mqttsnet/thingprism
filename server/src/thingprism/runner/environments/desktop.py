"""Whether a program still shows a window. On macOS a browser stays open after its last one is closed.

The system's list of windows says which program each one belongs to and how large it is. Titles and
contents would need the user's permission; they are not asked for.
"""

import ctypes
import sys
from ctypes import c_bool, c_double, c_int, c_long, c_longlong, c_uint32, c_void_p
from functools import cache
from typing import Any

SMALLEST = 120.0
"""Menus, hints and invisible helpers are windows as well."""
_FRAMEWORKS = "/System/Library/Frameworks/{0}.framework/{0}"
_ALL_WINDOWS, _NUMBER_64 = 0, 4


class _Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double)]


@cache
def _system() -> tuple[Any, Any]:
    graphics = ctypes.CDLL(_FRAMEWORKS.format("CoreGraphics"))
    basics = ctypes.CDLL(_FRAMEWORKS.format("CoreFoundation"))
    graphics.CGWindowListCopyWindowInfo.argtypes = [c_uint32, c_uint32]
    graphics.CGWindowListCopyWindowInfo.restype = c_void_p
    graphics.CGRectMakeWithDictionaryRepresentation.argtypes = [c_void_p, c_void_p]
    graphics.CGRectMakeWithDictionaryRepresentation.restype = c_bool
    basics.CFArrayGetCount.argtypes, basics.CFArrayGetCount.restype = [c_void_p], c_long
    basics.CFArrayGetValueAtIndex.argtypes = [c_void_p, c_long]
    basics.CFArrayGetValueAtIndex.restype = c_void_p
    basics.CFDictionaryGetValue.argtypes = [c_void_p, c_void_p]
    basics.CFDictionaryGetValue.restype = c_void_p
    basics.CFNumberGetValue.argtypes = [c_void_p, c_int, c_void_p]
    basics.CFNumberGetValue.restype = c_bool
    basics.CFRelease.argtypes, basics.CFRelease.restype = [c_void_p], None
    return graphics, basics


def has_window(pid: int) -> bool | None:
    """``None``: this system is not asked, or did not answer."""
    if sys.platform != "darwin":
        return None
    try:
        return any(width >= SMALLEST and height >= SMALLEST for width, height in _windows(pid))
    except (OSError, ValueError, AttributeError):
        return None


def _windows(pid: int) -> list[tuple[float, float]]:
    graphics, basics = _system()
    key = {name: c_void_p.in_dll(graphics, f"kCGWindow{name}") for name in ("OwnerPID", "Layer", "Bounds")}
    listed = graphics.CGWindowListCopyWindowInfo(_ALL_WINDOWS, 0)
    if not listed:
        raise OSError("no list of windows")

    def number(entry: int, name: str) -> int | None:
        found, value = basics.CFDictionaryGetValue(entry, key[name]), c_longlong()
        good = found and basics.CFNumberGetValue(found, _NUMBER_64, ctypes.byref(value))
        return value.value if good else None

    sizes: list[tuple[float, float]] = []
    try:
        for index in range(basics.CFArrayGetCount(listed)):
            entry = basics.CFArrayGetValueAtIndex(listed, index)
            if number(entry, "OwnerPID") != pid or number(entry, "Layer") != 0:
                continue
            rect = _Rect()
            bounds = basics.CFDictionaryGetValue(entry, key["Bounds"])
            if bounds and graphics.CGRectMakeWithDictionaryRepresentation(bounds, ctypes.byref(rect)):
                sizes.append((rect.width, rect.height))
    finally:
        basics.CFRelease(listed)
    return sizes
