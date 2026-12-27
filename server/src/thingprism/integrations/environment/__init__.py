"""The environment of an account: what every web page of it is opened with.

One building block for all of them: signing in, chat, work sites. Settings of a person's own browser
and nothing else: storage of its own, the way out through the account's proxy, time zone and language,
what a page may ask for. No hardware trait is changed or made up, no script is added to a page, and a
place that differs from the real one is never reported.

- ``settings``: what the user chose for one account.
- ``engines``: what each way to show a page can do on each system, and which one to take.
- ``chromium``: the switches and preferences of Chrome and Edge for it.

Pure: no database, no clock, no network. ``runner/environments`` opens the windows.
"""

from .engines import Applies, Engine, System, applies, choose, measured_tight
from .settings import EnvironmentSettings, WindowSettings

__all__ = [
    "Applies",
    "Engine",
    "EnvironmentSettings",
    "System",
    "WindowSettings",
    "applies",
    "choose",
    "measured_tight",
]
