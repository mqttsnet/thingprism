"""Pages of accounts on a computer, with a stand-in for the browser. Nothing is shown and no site is asked.

``test_environment_chrome.py`` looks at the real browser, where there is one."""

import json
import threading
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.environment import EnvironmentSettings
from thingprism.integrations.providers.base import Machine, ToolFailed
from thingprism.runner.environments import Check, Environments, PageSpec, browsers, checking
from thingprism.runner.environments.checking import check
from thingprism.runner.environments.windows import page_key, waits_on_this_computer
from thingprism.runner.host import Host
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.protocol import Command, Kind, ProxySpec

from .computer import wait_until
from .fake_tools import FakeTools
from .proxy_fakes import FakeProxy, http_proxy, site


class Desk:
    def __init__(self, root: Path) -> None:
        self.tools = FakeTools(root / "bin")
        self.tools.install("browser")
        self.home = root / "home"
        self.home.mkdir()
        self.profiles = Profiles(root / "tp")
        self.has_browser = True
        self.environments = self.new()

    def new(self) -> Environments:
        return Environments(self.profiles, self.machine, look_every=0.05)

    def machine(self) -> Machine:
        def find(name: str) -> Path | None:
            return self.tools.path("browser") if self.has_browser and name == "google-chrome" else None

        return Machine(system="linux", home=self.home, environ={"PATH": "/usr/bin:/bin"}, find_command=find)

    def notes(self, kind: str) -> list[dict[str, Any]]:
        file = self.tools.bin / "browser.jsonl"
        lines = file.read_text().splitlines() if file.exists() else []
        return [n for n in map(json.loads, lines) if n["kind"] == kind]

    def note(self, kind: str, number: int = 1) -> dict[str, Any]:
        wait_until(lambda: len(self.notes(kind)) >= number)
        return self.notes(kind)[number - 1]


@pytest.fixture
def desk(tmp_path: Path) -> Iterator[Desk]:
    made = Desk(tmp_path)
    yield made
    made.environments.stop()


@pytest.fixture
def proxy() -> Iterator[FakeProxy]:
    with site() as there, http_proxy(there.port) as found:
        yield found


def through(proxy: FakeProxy) -> ProxySpec:
    return ProxySpec(kind="http", host="127.0.0.1", port=proxy.port)


def page(proxy: FakeProxy | None = None, **more: Any) -> PageSpec:
    values = {"identity_id": uuid.uuid4(), "provider": "p", "url": "http://chat.test/"} | more
    return PageSpec(**values, proxy=through(proxy) if proxy else None)


# ---------------------------------------------------------------- what the browser is told


def test_it_starts_with_the_environment_of_the_account(desk: Desk, proxy: FakeProxy) -> None:
    desk.environments.open(page(proxy, timezone="Asia/Tokyo", locale="ja-JP"))
    start = desk.note("start")
    assert (start["tz"], start["language"]) == ("Asia/Tokyo", "ja_JP")
    assert {
        "--lang=ja-JP",
        "--accept-lang=ja-JP",
        "--no-first-run",
        "--disable-sync",
        "--webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--proxy-bypass-list=<-loopback>",
    } <= set(start["args"])
    assert not any("remote-debugging" in a or "automation" in a for a in start["args"]), (
        "it is not controlled"
    )
    assert start["prefs"]["webrtc"]["ip_handling_policy"] == "disable_non_proxied_udp"
    assert start["prefs"]["profile"]["default_content_setting_values"]["geolocation"] == 2
    assert desk.note("page")["status"] == 200 and proxy.asked


def test_what_is_not_chosen_stays_as_the_computer_has_it(desk: Desk) -> None:
    desk.environments.open(
        page(settings=EnvironmentSettings(webrtc_proxy_only=False, block_local=False, geolocation="ask"))
    )
    start = desk.note("start")
    assert start["tz"] is None and start["language"] is None
    assert not any(a.startswith(("--lang", "--accept", "--proxy", "--webrtc")) for a in start["args"])
    assert start["prefs"]["profile"]["default_content_setting_values"] == {"geolocation": 3}


def test_accounts_do_not_share_a_directory_and_keep_their_own(desk: Desk, proxy: FakeProxy) -> None:
    one, two = page(proxy), page(proxy)
    for spec in (one, two):
        desk.environments.open(spec)
    desk.note("start", 2)
    first, second = (desk.profiles.find("window", page_key(s.identity_id)) for s in (one, two))
    assert first != second and {n["profile"] for n in desk.notes("start")} == {str(first), str(second)}
    desk.environments.close(one.identity_id)
    desk.environments.open(one)
    assert desk.note("start", 3)["profile"] == str(first), "made once, used for good"


# ---------------------------------------------------------------- the way out


def test_only_the_browser_gets_through_the_relay(desk: Desk, proxy: FakeProxy) -> None:
    import http.client

    opened = desk.environments.open(page(proxy))
    assert desk.note("page")["status"] == 200
    assert opened.relay is not None
    stranger = http.client.HTTPConnection("127.0.0.1", opened.relay.port, timeout=5)
    stranger.request("GET", "http://chat.test/")
    assert stranger.getresponse().status == 403


def test_a_held_page_gets_nothing_more_and_never_goes_direct(desk: Desk, proxy: FakeProxy) -> None:
    spec = page(proxy)
    desk.environments.open(spec)
    desk.note("page")
    before = len(proxy.asked)
    desk.environments.hold(spec.identity_id, "代理断开了")
    desk.environments.open(spec)  # one more page in the same browser
    assert desk.note("page", 2)["status"] == 502 and "代理断开了" in desk.note("page", 2)["body"]
    assert len(proxy.asked) == before
    desk.environments.resume(spec.identity_id)
    desk.environments.open(spec)
    assert desk.note("page", 3)["status"] == 200
    assert not any(p["direct"] for p in desk.notes("page"))


def test_a_page_cannot_reach_this_computer(desk: Desk, proxy: FakeProxy) -> None:
    with _here() as (port, asked):
        desk.environments.open(page(proxy, url=f"http://127.0.0.1:{port}/api"))
        assert desk.note("page")["status"] == 403
        assert asked == []


def test_the_official_programs_own_address_is_the_exception(desk: Desk, proxy: FakeProxy) -> None:
    """The page of a sign-in comes back to a port on this computer where the program waits for it."""
    with _here() as (port, asked):
        url = f"http://auth.test/authorize?redirect_uri=http%3A%2F%2F127.0.0.1%3A{port}%2Fcb&state=x"
        opened = desk.environments.open(page(proxy, url=url))
        assert opened.reach == (f"127.0.0.1:{port}",)
        assert not desk.note("page")["direct"]
        desk.environments.open(opened.spec.model_copy(update={"url": f"http://127.0.0.1:{port}/cb?code=1"}))
        assert desk.note("page", 2)["direct"] and asked == ["/cb?code=1"]


@pytest.mark.parametrize(
    ("back", "expected"),
    [
        ("http://localhost:1455/auth/callback", ("localhost:1455",)),
        ("http://[::1]:8000/", ("[::1]:8000",)),
        ("http://localhost/", ()),
        ("http://192.168.1.1:80/", ()),
        ("https://localhost:1455/", ()),
        ("http://localhost.evil.test:80/", ()),
    ],
)
def test_nothing_else_is_an_exception(back: str, expected: tuple[str, ...]) -> None:
    from urllib.parse import quote

    assert waits_on_this_computer(f"https://auth.test/a?redirect_uri={quote(back)}") == expected


# ---------------------------------------------------------------- one browser per account


def test_a_second_page_goes_to_the_running_browser(desk: Desk, proxy: FakeProxy) -> None:
    spec = page(proxy)
    first = desk.environments.open(spec)
    desk.note("page")
    assert desk.environments.open(spec.model_copy(update={"url": "http://chat.test/two"})) is first
    assert desk.note("forwarded")["url"] == "http://chat.test/two"
    relay = f"--proxy-server={first.relay.server}" if first.relay else ""
    assert all(relay in n["args"] for n in desk.notes("start")), (
        "if it became the first, it must not go direct"
    )
    changed = spec.model_copy(update={"timezone": "Asia/Seoul"})
    second = desk.environments.open(changed)
    assert second is not first and first.ended.is_set(), "switches cannot be changed while it runs"
    assert desk.note("end")["pid"] == first.process.pid


def test_its_end_is_noticed_and_the_relay_goes_with_it(desk: Desk, proxy: FakeProxy) -> None:
    opened = desk.environments.open(page(proxy))
    (Path(desk.note("page")["profile"]) / "close").touch()
    assert opened.wait(10) and opened.why is None
    assert opened.relay is not None and not desk.environments.is_open(opened.spec.identity_id)
    with pytest.raises(OSError):
        _connect(opened.relay.port)


def test_where_a_browser_stays_without_a_window_it_is_ended(desk: Desk) -> None:
    shows = threading.Event()
    shows.set()
    desk.environments._has_window = lambda _pid: shows.is_set()
    opened = desk.environments.open(page(url="http://127.0.0.1:9/"))
    assert not opened.wait(0.5)
    shows.clear()
    assert opened.wait(10)


def test_the_browser_of_the_last_run_is_ended_first(desk: Desk, proxy: FakeProxy) -> None:
    spec = page(proxy)
    left = desk.environments.open(spec)
    desk.note("page")
    again = desk.new()  # as after a crash of ThingPrism: nothing is known but what is on disk
    again.end_leftovers()
    assert left.wait(10)
    assert again.open(spec).process.pid != left.process.pid
    again.stop()


def test_without_a_browser_nothing_opens(desk: Desk, proxy: FakeProxy) -> None:
    desk.has_browser = False
    with pytest.raises(ToolFailed) as failed:
        desk.environments.open(page(proxy))
    assert failed.value.reason.code == "browser_missing"


def test_nothing_opens_where_others_could_use_the_relay(
    desk: Desk, proxy: FakeProxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("thingprism.runner.environments.windows.can_tell", lambda: False)
    with pytest.raises(ToolFailed) as failed:
        desk.environments.open(page(proxy))
    assert failed.value.reason.code == "relay_owner_unknown" and desk.notes("start") == []
    desk.environments.open(page())  # without a proxy there is no relay to borrow


def test_forgetting_deletes_what_the_pages_stored(desk: Desk) -> None:
    spec = page(url="http://127.0.0.1:9/")
    opened = desk.environments.open(spec)
    folder = Path(desk.note("start")["profile"])
    wait_until(lambda: (folder / "Cookies").exists())
    desk.environments.forget(spec.identity_id)
    assert opened.ended.is_set() and not folder.exists()
    assert desk.profiles.find("window", page_key(spec.identity_id)) is None


@pytest.mark.parametrize("silent", ["RTCPeerConnection", "toDataURL", "webgl"])
def test_a_part_that_never_answers_is_unknown_and_the_rest_counts(
    desk: Desk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, silent: str
) -> None:
    monkeypatch.setattr(checking, "PART_SECONDS", 0.5)
    desk.tools.set(browser_says_nothing_of=[silent])
    seen = check(
        Check(identity_id=uuid.uuid4(), provider="p", timezone="Asia/Tokyo"), desk.machine(), tmp_path
    )
    known = {"RTCPeerConnection": seen.webrtc, "toDataURL": seen.canvas_hash, "webgl": seen.webgl_hash}
    assert [name for name, value in known.items() if value is None] == [silent]
    assert seen.timezone == "Asia/Tokyo" and seen.browser == "Chrome 159"


def test_no_test_reaches_a_browser_of_this_computer(tmp_path: Path) -> None:
    """See ``no_real_browser`` in conftest."""
    real = Machine(system="linux", home=tmp_path, find_command=lambda _name: Path("/usr/bin/google-chrome"))
    with pytest.raises(AssertionError, match="real browser"):
        browsers.find(real)
    with pytest.raises(AssertionError, match=r"tried to open"):
        Host(Profiles(tmp_path / "tp")).sign_ins._open_url("https://a.test/")


# ---------------------------------------------------------------- the commands of the server


def test_a_page_answers_when_it_is_there_and_when_it_is_closed(desk: Desk, proxy: FakeProxy) -> None:
    host = Host(desk.profiles, machine=desk.machine, environments=desk.environments)
    spec, said = page(proxy), []
    command = Command(id=uuid.uuid4(), kind=Kind.PAGE_OPEN, payload=spec.model_dump(mode="json"))
    reply = lambda result, **how: said.append((result["state"], how.get("final", True)))  # noqa: E731
    thread = threading.Thread(target=host.handle, args=(command, reply))
    thread.start()
    wait_until(lambda: said == [("open", False)])
    act = {"identity_id": str(spec.identity_id), "action": "close"}
    host.handle(Command(id=uuid.uuid4(), kind=Kind.PAGE_ACT, payload=act), lambda *_a, **_k: None)
    thread.join(10)
    assert said == [("open", False), ("closed", True)]


# ---------------------------------------------------------------- the check


def test_a_check_reads_the_environment_with_an_empty_profile(desk: Desk, tmp_path: Path) -> None:
    spec = Check(identity_id=uuid.uuid4(), provider="p", timezone="Asia/Tokyo", locale="ja-JP",
                 exit_url="http://ip.test/json")  # fmt: skip
    with _here(body='{"ip": "203.0.113.7", "country": "JP"}') as (port, _asked), http_proxy(port) as proxy:
        seen = check(spec.model_copy(update={"proxy": through(proxy)}), desk.machine(), tmp_path)
    assert (seen.exit_ip, seen.timezone, seen.locale, seen.dates) == (
        "203.0.113.7", "Asia/Tokyo", "ja-JP", "ja-JP",
    )  # fmt: skip
    assert seen.webrtc is True and seen.browser == "Chrome 159" and seen.webgl_renderer == "A renderer"
    assert seen.canvas_hash != seen.webgl_hash and len(seen.canvas_hash or "") == 8
    folder = Path(desk.note("start")["profile"])
    assert folder.parent == tmp_path and not folder.exists(), "not the account's own, and gone afterwards"


def test_a_leak_and_a_silent_service_are_told(desk: Desk, tmp_path: Path) -> None:
    settings = EnvironmentSettings(webrtc_proxy_only=False)
    spec = Check(identity_id=uuid.uuid4(), provider="p", settings=settings, exit_url="http://ip.test/json")
    with _here(body="<h1>not found</h1>") as (port, _asked), http_proxy(port) as proxy:
        seen = check(spec.model_copy(update={"proxy": through(proxy)}), desk.machine(), tmp_path)
    assert seen.webrtc is False and seen.exit_ip is None


def test_without_the_address_service_everything_else_still_counts(desk: Desk, tmp_path: Path) -> None:
    spec = Check(
        identity_id=uuid.uuid4(), provider="p", timezone="Asia/Tokyo", exit_url="http://127.0.0.1:9/json"
    )
    seen = check(spec, desk.machine(), tmp_path)
    assert seen.exit_ip is None and seen.timezone == "Asia/Tokyo" and seen.browser == "Chrome 159"


# ---------------------------------------------------------------- helpers


class _here:
    """A server on this computer. ``(port, paths it was asked for)``."""

    def __init__(self, body: str = "mine") -> None:
        self.body = body

    def __enter__(self) -> tuple[int, list[str]]:
        asked: list[str] = []
        body = self.body.encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                asked.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        often = {"poll_interval": 0.02}
        threading.Thread(target=self.server.serve_forever, kwargs=often, daemon=True).start()
        return self.server.server_address[1], asked

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()


def _connect(port: int) -> None:
    import socket

    socket.create_connection(("127.0.0.1", port), timeout=2).close()
