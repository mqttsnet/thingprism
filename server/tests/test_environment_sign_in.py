"""An official sign-in whose page opens in the account's own window, from the program to the browser and
back. The program and the browser are stand-ins; the relay, the engine and the sign-in are not."""

import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from thingprism.integrations.providers.base import Machine
from thingprism.runner.environments import Environments, browsers
from thingprism.runner.environments.sign_in import open_in_browser
from thingprism.runner.host import Host
from thingprism.runner.protocol import Command, Kind

from .computer import Computer, wait_until
from .proxy_fakes import FakeProxy, http_proxy, site


class Here(Computer):
    """The computer of the other tests, with a browser."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.tools.install("browser")
        self.has_browser = True
        self.environments = Environments(self.profiles, self.machine, look_every=0.05)
        self.host = Host(
            self.profiles,
            machine=self.machine,
            supervisor=self.supervisor,
            open_url=self.opened.append,
            environments=self.environments,
        )

    def machine(self) -> Machine:
        """Its only browser is the stand-in, whatever the computer that runs the tests has."""
        found = super().machine()

        def find(name: str) -> Path | None:
            if name in browsers.LINUX:
                mine = name == "google-chrome" and getattr(self, "has_browser", False)
                return self.tools.path("browser") if mine else None
            return found.find_command(name)

        return Machine(system="linux", home=found.home, environ=found.environ, find_command=find)


@pytest.fixture
def here(tmp_path: Path) -> Iterator[Here]:
    made = Here(tmp_path)
    yield made
    made.environments.stop()
    made.close()


@pytest.fixture
def proxy() -> Iterator[FakeProxy]:
    with site() as there, http_proxy(there.port) as found:
        yield found


class SignIn:
    def __init__(self, here: Here, proxy: FakeProxy | None, **place: Any) -> None:
        self.id, self.account = uuid.uuid4(), uuid.uuid4()
        self.answers: list[dict[str, Any]] = []
        self.over = threading.Event()
        way = {"kind": "http", "host": "127.0.0.1", "port": proxy.port} if proxy else None
        page = {"identity_id": str(self.account), "provider": "codex", "url": "about:blank", "proxy": way}
        payload = {
            "sign_in_id": str(self.id),
            "method": "browser",
            "account": {"id": str(self.account), "provider": "codex", "email": "a@example.com"},
            "place": place or {"page": page},
        }
        command = Command(id=uuid.uuid4(), kind=Kind.SIGN_IN, payload=payload)
        threading.Thread(target=here.host.handle, args=(command, self._reply), daemon=True).start()

    def _reply(self, result: dict[str, Any], *, final: bool = True, **_more: Any) -> None:
        self.answers.append(result)
        if final:
            self.over.set()


def notes(here: Here, kind: str) -> list[dict[str, Any]]:
    import json

    file = here.tools.bin / "browser.jsonl"
    lines = file.read_text().splitlines() if file.exists() else []
    return [n for n in map(json.loads, lines) if n["kind"] == kind]


def test_the_page_opens_in_the_window_of_the_account(here: Here, proxy: FakeProxy) -> None:
    begun = SignIn(here, proxy)
    wait_until(lambda: notes(here, "page"))
    page = notes(here, "page")[0]
    assert page["direct"] is False and "authorize" in page["url"], "out through the account's proxy"
    assert here.opened == [], "the user's own browser is left alone"
    here.host.handle(
        Command(id=uuid.uuid4(), kind=Kind.SIGN_IN_CANCEL, payload={"sign_in_id": str(begun.id)}),
        lambda *_a, **_k: None,
    )
    assert begun.over.wait(15) and begun.answers[-1]["state"] == "cancelled"
    wait_until(lambda: notes(here, "end"))
    assert not here.environments.is_open(begun.account), "the window goes with the sign-in"


def test_the_end_comes_back_from_that_window_only(here: Here, proxy: FakeProxy) -> None:
    """The site sends the page back to a port on this computer where the program waits for it."""
    here.tools.set(browser_signs_in=True, email="a@example.com")
    begun = SignIn(here, proxy)
    assert begun.over.wait(25), [
        (n["url"][-90:], n["status"], n["direct"], n["body"][:80]) for n in notes(here, "page")
    ]
    last = begun.answers[-1]
    assert (last["state"], last["identity"]["email"]) == ("done", "a@example.com")
    back = [p for p in notes(here, "page") if "/auth/callback" in p["url"]]
    assert back and back[0]["direct"] is True and back[0]["url"].startswith("http://localhost:")
    wait_until(lambda: notes(here, "end"))
    assert not here.environments.is_open(begun.account), "it closes by itself"


def test_closing_the_window_ends_the_sign_in_and_says_so(here: Here, proxy: FakeProxy) -> None:
    begun = SignIn(here, proxy)
    wait_until(lambda: notes(here, "page"))
    (Path(notes(here, "page")[0]["profile"]) / "close").touch()
    assert begun.over.wait(20)
    last = begun.answers[-1]
    assert (last["state"], last["reason"]["code"]) == ("failed", "sign_in_window_closed")


def test_without_a_browser_it_fails_and_opens_no_other(here: Here, proxy: FakeProxy) -> None:
    here.has_browser = False
    begun = SignIn(here, proxy)
    assert begun.over.wait(20)
    assert begun.answers[-1]["reason"]["code"] == "browser_missing" and here.opened == []


def test_the_users_own_browser_only_when_chosen(here: Here) -> None:
    begun = SignIn(here, None, page=None, browser="default")
    wait_until(lambda: here.opened)
    assert notes(here, "start") == []
    here.host.sign_ins.cancel(
        Command(id=uuid.uuid4(), kind=Kind.SIGN_IN_CANCEL, payload={"sign_in_id": str(begun.id)}),
        lambda *_a, **_k: None,
    )
    assert begun.over.wait(15)


def test_a_named_browser_is_that_one_or_none(tmp_path: Path) -> None:
    (tmp_path / "Safari.app").mkdir()
    started: list[list[str]] = []
    mac = Machine(system="macos", home=tmp_path, app_dirs=(tmp_path,))
    start = lambda command, _env, _folder: started.append(list(command))  # noqa: E731
    open_in_browser("safari", "https://a.test/", mac, lambda _url: None, start)
    assert started == [["/usr/bin/open", "-a", "Safari", "https://a.test/"]]
    from thingprism.integrations.providers.base import ToolFailed

    with pytest.raises(ToolFailed) as failed:
        open_in_browser("edge", "https://a.test/", mac, lambda _url: None, start)
    assert failed.value.reason.code == "browser_named_missing"
    program = tmp_path / "Microsoft/Edge/Application/msedge.exe"
    program.parent.mkdir(parents=True)
    program.touch()
    windows = Machine(system="windows", home=tmp_path, environ={"ProgramFiles": str(tmp_path)})
    open_in_browser("edge", "https://a.test/", windows, lambda _url: None, start)
    assert started[-1] == [str(program), "https://a.test/"]
