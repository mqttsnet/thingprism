"""The environments of accounts, for the other modules.

- ``choosing``: what was chosen for the pages of an account, and moving that to another computer.
- ``places``: on which computers its pages were opened, and what a check saw there.
- ``opening``: from an account to a page that may be opened. Nobody opens one in another way.
- ``checking``: looking at an environment, and comparing it with what was set.

It knows accounts by their identity id only and imports nothing of them, so that the accounts module can
ask here for time zone and language. Whoever has a member's request in hand asks the accounts module
first whether that member may see the account.
"""

from thingprism.core.live_rows import follow
from thingprism.integrations.environment import EnvironmentSettings

from .checking import start_for_computer
from .choosing import change, on_region_changed, portable, region, restore, settings_in, settings_of
from .models import AccountEnvironment, EnvironmentPlace
from .opening import Owner, applies_there, blocked_now, engine_note, engine_of, page_spec, usable_device
from .places import clear, device_of, forget, seen

__all__ = [
    "EnvironmentSettings",
    "Owner",
    "applies_there",
    "blocked_now",
    "change",
    "clear",
    "device_of",
    "engine_note",
    "engine_of",
    "forget",
    "on_region_changed",
    "page_spec",
    "portable",
    "region",
    "restore",
    "seen",
    "settings_in",
    "settings_of",
    "start_for_computer",
    "usable_device",
]

follow(AccountEnvironment, "environments", permission="accounts.read", id=lambda row: row.identity_id)
follow(
    EnvironmentPlace,
    "environments",
    permission="accounts.read",
    id=lambda row: row.identity_id or row.device_id,
    device_id=lambda row: row.device_id,
    quiet={"opened_at"},
)
