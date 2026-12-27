"""Web pages of an account on this computer, each account in an environment of its own.

The only place that opens such a page: signing in, chat and work sites all come here with a ``PageSpec``.

- ``spec``: what is asked for, and what is answered.
- ``browsers``: the installed Chrome or Edge.
- ``windows``: opening one, keeping its way out, noticing its end.
- ``checking``: what a web site would see, read on a page of our own.
- ``desktop``: whether a program of macOS still shows a window.
"""

from .spec import Check, PageSpec, Seen
from .windows import Environments

__all__ = ["Check", "Environments", "PageSpec", "Seen"]
