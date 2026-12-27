"""The installed browser itself, on a page of ours, with an empty profile and a stand-in for the internet.

A new version may ignore a switch without a word, as it did with the former name of the WebRTC one. Then
this fails, and what it protects from would have happened to users. Skipped where no browser is
installed; browsers refuse to run as root.
"""

import os
import uuid
from pathlib import Path

import pytest

from thingprism.integrations.environment import EnvironmentSettings
from thingprism.integrations.providers.base import ToolFailed
from thingprism.runner.environments import Check, Seen, browsers
from thingprism.runner.environments.checking import check
from thingprism.runner.protocol import ProxySpec
from thingprism.runner.this_computer import this_machine

from .proxy_fakes import http_proxy, site

MACHINE = this_machine()
pytestmark = [
    pytest.mark.real_browser,
    pytest.mark.skipif(
        MACHINE.system == "windows" or os.geteuid() == 0 or browsers.find(MACHINE) is None,
        reason="no browser to look at",
    ),
]


def look(folder: Path, settings: EnvironmentSettings) -> Seen:
    with site() as there, http_proxy(there.port) as proxy:
        spec = Check(
            identity_id=uuid.uuid4(),
            provider="p",
            settings=settings,
            timezone="Asia/Tokyo",
            locale="ja-JP",
            proxy=ProxySpec(kind="http", host="127.0.0.1", port=proxy.port),
        )
        try:
            return check(spec, MACHINE, folder)
        except ToolFailed as exc:  # the very first start of a browser on a busy machine can take too long
            assert exc.reason.code == "check_failed"
            return check(spec, MACHINE, folder)


def test_the_browser_follows_the_environment(tmp_path: Path) -> None:
    seen = look(tmp_path, EnvironmentSettings())
    assert (seen.timezone, seen.locale) == ("Asia/Tokyo", "ja-JP")
    assert (seen.dates or "").startswith("ja")
    assert seen.webrtc is True, "WebRTC goes out beside the proxy"
    assert seen.browser and seen.canvas_hash


def test_the_check_would_notice_a_way_beside_the_proxy(tmp_path: Path) -> None:
    assert look(tmp_path, EnvironmentSettings(webrtc_proxy_only=False)).webrtc is False
