"""Signing in through the official programs: every way, and every way it can go wrong."""

import threading
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import (
    LoginMethod,
    SignInProgress,
    SignInRequest,
    SignInRun,
    ToolCall,
)
from thingprism.integrations.providers.common import callback as callbacks
from thingprism.integrations.providers.registry import registry
from thingprism.runner.protocol import AccountSpec

from .computer import Computer, wait_until
from .fake_tools import SECRET, alive


@pytest.fixture
def computer(tmp_path: Path) -> Iterator[Computer]:
    made = Computer(tmp_path)
    yield made
    made.close()


class Attempt:
    """A sign-in running on a thread, as in the runner."""

    def __init__(self, computer: Computer, account: AccountSpec, method: str, **more) -> None:
        self.seen: list[SignInProgress] = []
        call: ToolCall = computer.call(
            account, **({"api_key": more.pop("api_key")} if "api_key" in more else {})
        )
        provider = registry.get(account.provider)
        assert provider is not None and provider.sign_in is not None
        self.run: SignInRun = provider.sign_in.start(
            SignInRequest(
                method=LoginMethod(method), call=call, report=self.seen.append,
                open_url=computer.opened.append, timeout=more.get("timeout", 20),
            )
        )  # fmt: skip
        self.result: SignInProgress | None = None
        self._thread = threading.Thread(target=self._go, daemon=True)
        self._thread.start()

    def _go(self) -> None:
        self.result = self.run.run()

    @property
    def now(self) -> SignInProgress:
        return self.seen[-1] if self.seen else SignInProgress()

    def link(self) -> str:
        wait_until(lambda: self.now.url)
        assert self.now.url is not None
        return self.now.url

    def end(self) -> SignInProgress:
        self._thread.join(20)
        assert self.result is not None, "it is still running"
        return self.result


def landing(link: str, code: str = "good") -> str:
    """Where the browser ends up after signing in with this link."""
    target = callbacks.Callback.from_link(link)
    assert target is not None
    return f"http://localhost:{target.port}{target.path}?code={code}&state={target.state}"


def code_of(reason: Reason | None) -> str | None:
    return reason.code if reason else None


# ------------------------------------------------------------------ every way in


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_in_the_browser(computer: Computer, tool: str) -> None:
    attempt = Attempt(computer, computer.account(tool), "browser")
    wait_until(lambda: computer.opened)
    assert computer.opened == [attempt.link()]
    assert attempt.now.state == "waiting_browser"
    urllib.request.urlopen(landing(attempt.link()), timeout=10).read()  # noqa: S310 - on this computer
    done = attempt.end()
    assert done.state == "done" and done.identity is not None
    assert done.identity.email == "work@example.com" and done.identity.key and done.identity.hint


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_with_the_link_in_another_window(computer: Computer, tool: str) -> None:
    attempt = Attempt(computer, computer.account(tool), "link")
    link = attempt.link()
    assert attempt.now.state == "waiting_paste"
    pasted = landing(link) if callbacks.Callback.from_link(link) else f"good#{link.split('state=')[1]}"
    assert attempt.run.paste(f"  {pasted}\n") is None
    assert attempt.end().state == "done"
    assert computer.opened == [], "nobody asked for the browser"


def test_with_a_device_code(computer: Computer) -> None:
    attempt = Attempt(computer, computer.account("codex"), "device_code")
    wait_until(lambda: attempt.now.user_code)
    assert (attempt.now.user_code, attempt.now.state) == ("K7QD-M2XPW", "waiting_code")
    assert attempt.now.url == "https://auth.openai.com/codex/device"
    computer.tools.set(consent=True)
    assert attempt.end().state == "done"


@pytest.mark.parametrize("method", ["link", "device_code"])
def test_with_an_older_codex(computer: Computer, method: str) -> None:
    computer.tools.set(old=True)
    attempt = Attempt(computer, computer.account("codex"), method)
    link = attempt.link()
    if method == "link":
        assert attempt.run.paste(landing(link)) is None
    else:
        wait_until(lambda: attempt.now.user_code == "K7QD-M2XPW")
        computer.tools.set(consent=True)
    assert attempt.end().state == "done"


def test_with_an_api_key_that_never_shows(computer: Computer) -> None:
    done = Attempt(computer, computer.account("codex"), "api_key", api_key="sk-secret-key").end()
    assert done.state == "done" and done.identity is not None and done.identity.plan == "API Key"
    assert "sk-secret-key" not in str(computer.tools.calls)


# ------------------------------------------------------------------ and what goes wrong


@pytest.mark.parametrize("tool", ["codex", "claude"])
def test_wrong_pastes_say_what_is_wrong(computer: Computer, tool: str) -> None:
    attempt = Attempt(computer, computer.account(tool), "link")
    link = attempt.link()
    assert code_of(attempt.run.paste("")) == "paste_empty"
    assert code_of(attempt.run.paste(link)) == "paste_first_link"
    assert code_of(attempt.run.paste("https://example.com/?code=1")) == "paste_wrong_address"
    assert not attempt.now.over
    attempt.run.cancel()
    assert code_of(attempt.end().reason) == "sign_in_cancelled"
    assert code_of(attempt.run.paste("later#x")) == "sign_in_not_waiting"


def test_the_address_of_an_earlier_sign_in_is_refused(computer: Computer) -> None:
    first = Attempt(computer, computer.account("codex"), "link")
    old = landing(first.link())
    first.run.cancel()
    first.end()
    second = Attempt(computer, computer.account("codex"), "link")
    port = landing(second.link()).split("/auth")[0]
    assert code_of(second.run.paste(old)) in ("paste_wrong_address", "paste_other_sign_in")
    assert code_of(second.run.paste(port + "/auth" + old.split("/auth")[1])) == "paste_other_sign_in"
    assert code_of(second.run.paste(landing(second.link()).replace("code=good&", ""))) == "paste_no_code"
    assert (
        code_of(second.run.paste(landing(second.link()).replace("code=good", "error=access_denied")))
        == "sign_in_declined"
    )
    assert second.run.paste(landing(second.link())) is None
    assert second.end().state == "done"


def test_a_wrong_code(computer: Computer) -> None:
    attempt = Attempt(computer, computer.account("claude"), "link")
    state = attempt.link().split("state=")[1]
    assert code_of(attempt.run.paste("two words#x y")) == "paste_not_code"
    assert attempt.run.paste(f"bad#{state}") is None
    assert code_of(attempt.end().reason) == "paste_code_refused"


@pytest.mark.parametrize("tool", ["codex", "claude"])
@pytest.mark.parametrize("how", ["timeout", "cancel"])
def test_nothing_is_left_running(computer: Computer, tool: str, how: str) -> None:
    attempt = Attempt(computer, computer.account(tool), "link", timeout=2 if how == "timeout" else 20)
    attempt.link()
    pids = [c["pid"] for c in computer.tools.calls]
    if how == "cancel":
        attempt.run.cancel()
    done = attempt.end()
    assert (done.state, code_of(done.reason)) == (
        ("failed", "sign_in_timeout") if how == "timeout" else ("cancelled", "sign_in_cancelled")
    )
    assert pids and not any(alive(pid) for pid in pids)


def test_the_port_is_taken(computer: Computer) -> None:
    computer.tools.set(login_error="failed to start login server: Address already in use")
    assert code_of(Attempt(computer, computer.account("codex"), "browser").end().reason) == "port_busy"


def test_codex_says_no(computer: Computer) -> None:
    computer.tools.set(login_fails="access_denied: the user cancelled")
    attempt = Attempt(computer, computer.account("codex"), "link")
    attempt.run.paste(landing(attempt.link()))
    assert code_of(attempt.end().reason) == "sign_in_declined"


def test_no_token_in_anything_we_keep(computer: Computer) -> None:
    for tool in ("codex", "claude"):
        account = computer.account(tool)
        attempt = Attempt(computer, account, "link")
        link = attempt.link()
        attempt.run.paste(
            landing(link) if callbacks.Callback.from_link(link) else f"good#{link.split('state=')[1]}"
        )
        done = attempt.end()
        assert done.state == "done"
        kept = [p.model_dump_json() for p in attempt.seen] + attempt.run.output
        kept += [p.read_text() for p in computer.profiles.root.rglob(".tp/*.json")]
        assert SECRET not in "\n".join(kept)


def test_two_accounts_have_two_installation_ids(computer: Computer) -> None:
    hints: set[str | None] = set()
    for tool in ("codex", "claude"):
        for email in ("a@example.com", "b@example.com"):
            identity = computer.sign_in(computer.account(tool), email).identity
            assert identity is not None
            hints.add(identity.hint)
    assert len(hints) == 4
