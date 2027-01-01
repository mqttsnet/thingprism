"""A computer for tests: a home directory with a difficult name, fake official tools, no terminal.

Everything below ``Computer.root`` is temporary, and nothing here ever looks at the real home.
"""

import contextlib
import os
import signal
import subprocess
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from thingprism.integrations.providers.base import (
    Homes,
    LoginMethod,
    Machine,
    OpenMode,
    SignInProgress,
    SignInRequest,
    ToolCall,
)
from thingprism.integrations.providers.registry import registry
from thingprism.runner.instances.preparing import Preparer
from thingprism.runner.instances.profiles import Profiles
from thingprism.runner.instances.shellpath import find_command
from thingprism.runner.instances.supervisor import Supervisor
from thingprism.runner.protocol import AccountSpec, LaunchSpec, ToolSpec

from .fake_tools import FakeTools

HOSTILE = '我的 Mac\'s $HOME & 100% "x"'
"""Spaces, quotes, ``$``, ``&``, ``%`` and Chinese: names people really have."""


class Computer:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.home = root / HOSTILE
        self.home.mkdir(parents=True)
        self.tools = FakeTools(root / "tools $bin")
        self.tools.install("codex", "claude")
        self.project = self.home / "code & 项目"
        self.project.mkdir()
        self.environ: dict[str, str] = {
            "HOME": str(self.home),
            "PATH": f"{self.tools.bin}:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        self.windows: list[subprocess.Popen[bytes]] = []
        self.opened: list[str] = []
        """Addresses the browser was told to open."""
        self.profiles = Profiles(root / "tp")
        self.supervisor = self.new_supervisor()

    def new_supervisor(self) -> Supervisor:
        """As after a restart of ThingPrism: nothing is known but what is on disk."""
        return Supervisor(Preparer(self.profiles, registry, self.machine), open_terminal=self._terminal)

    def machine(self) -> Machine:
        machine = Machine(system="linux", home=self.home, environ=dict(self.environ))
        return Machine(
            system="linux",
            home=self.home,
            environ=dict(self.environ),
            find_command=lambda name: Path("/bin/sh") if name == "xterm" else find_command(name, machine),
        )

    def _terminal(self, command: Sequence[str]) -> None:
        """Opens no window: runs the script a terminal would have run, with a terminal's leftovers."""
        env = {**os.environ, "TERM": "xterm", "TERM_PROGRAM": "fake", "ANTHROPIC_API_KEY": "from-the-shell",
               "OPENAI_API_KEY": "from-the-shell"}  # fmt: skip
        self.windows.append(
            subprocess.Popen(  # noqa: S603 - our own script
                ["/bin/sh", command[-1]],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        )

    def close(self) -> None:
        self.tools.set(ignore_sigterm=False)
        for record in self.supervisor.records.all():
            with contextlib.suppress(ProcessLookupError):
                os.kill(record.process.pid, signal.SIGKILL)
        for window in self.windows:
            window.kill()
            window.wait()

    # ------------------------------------------------------------ accounts

    def account(self, provider: str, **more: Any) -> AccountSpec:
        return AccountSpec(id=uuid.uuid4(), provider=provider, **more)

    def homes(self, account: AccountSpec) -> Homes:
        return self.supervisor.preparer.homes(ToolSpec(account=account))

    def call(self, account: AccountSpec, timeout: float = 45.0, **secrets: Any) -> ToolCall:
        """The account's official program, prepared the way the runner does it."""
        spec = ToolSpec(account=account.model_copy(update=secrets))
        ready = self.supervisor.preparer.ready(spec, OpenMode.CLI, share=True, in_use=self.supervisor.in_use)
        return ready.call(timeout)

    def sign_in(self, account: AccountSpec, email: str) -> SignInProgress:
        """Through the device code or the pasted code: whatever needs no browser."""
        self.tools.set(email=email, consent=True)
        provider = registry.get(account.provider)
        assert provider is not None and provider.sign_in is not None
        seen: list[SignInProgress] = []
        method = LoginMethod.DEVICE_CODE
        if method not in provider.descriptor.login_methods:
            method = LoginMethod.LINK
        run = provider.sign_in.start(
            SignInRequest(
                method=method,
                call=self.call(account),
                report=seen.append,
                open_url=self.opened.append,
                timeout=20,
            )
        )
        if method is LoginMethod.LINK:

            def paste() -> None:
                wait_until(lambda: any(p.url for p in seen))
                state = next(p.url for p in seen if p.url).split("state=")[1].split("&")[0]
                run.paste(f"good#{state}")

            threading.Thread(target=paste, daemon=True).start()
        done = run.run()
        self.tools.set(consent=False)
        assert done.state == "done", (done, run.output)
        return done

    def spec(self, account: AccountSpec, **more: Any) -> LaunchSpec:
        values: dict[str, Any] = {
            "account": account,
            "instance_id": uuid.uuid4(),
            "run_id": uuid.uuid4(),
            "name": "商城'后端\"$x",
            "open_mode": "cli",
            "working_dir": str(self.project),
        }
        return LaunchSpec.model_validate(values | more)


def wait_until(check: Callable[[], object], timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.03)
