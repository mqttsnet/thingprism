"""This computer, doing what it is asked: one ``Host`` per computer, whoever asks.

A server may have several workspaces, and a computer may serve several servers; the directories,
the fixed sign-in port and the windows exist once. So all links share one host. Every command runs
on a thread of its own and answers through ``Reply``; an error becomes an answer with a reason,
never silence.
"""

import logging
import subprocess
import sys
import uuid
import webbrowser
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import replace
from ipaddress import ip_address
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, ValidationError

from thingprism.core.db import utcnow
from thingprism.core.redact import hiding, redact
from thingprism.core.schemas import Reason
from thingprism.core.trace import Trace, event, trace
from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.providers.base import (
    ActionContext,
    CliApiSwitch,
    Machine,
    OpenMode,
    Provider,
    ToolFailed,
    Usage,
)
from thingprism.integrations.providers.common import npm
from thingprism.integrations.providers.common.custom_tool import CommandUnclear, CustomTool, build
from thingprism.integrations.providers.common.files import read_json, write_json
from thingprism.integrations.providers.common.run import command as run_command
from thingprism.integrations.providers.registry import Registry, registry
from thingprism.integrations.toolkit.editing import EditFailed

from . import kept_services, resets
from .awake import Awake
from .carrying import Carrying
from .environments import Environments
from .environments.commands import PageCommands
from .instances import tools
from .instances.costly import CostlyReadings
from .instances.preparing import Preparer
from .instances.profiles import Profiles, window_key
from .instances.records import Record
from .instances.supervisor import Supervisor
from .moving import Moves
from .protocol import (
    PACKAGE_SECONDS,
    Command,
    GatewayAt,
    Kind,
    LaunchSpec,
    RunState,
    SwitchSpec,
    ToolSpec,
)
from .reasons import reason
from .screens import known as screens
from .screens.known import ScreenId
from .signing import AlreadyTold, Reply, SignIns
from .terminals import available
from .terminals.focus import bring_to_front
from .this_computer import ThisMachine

log = logging.getLogger("thingprism.runner")
ASK_SECONDS = 20.0


class ActionSpec(ToolSpec):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class UsageSpec(BaseModel):
    provider: str
    account_id: uuid.UUID | None = None
    """None: the tool's original directory, where all accounts that share their history write."""
    ack: str | None = None
    """The batch that has been taken in. Reading goes on behind it; without it, it is told again."""
    limit: int = 500


def _is_here(host: str) -> bool:
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


class ToolSwitchSpec(BaseModel):
    protocol: GatewayProtocol
    base_url: str = ""
    gateway: GatewayAt | None = None
    """Instead of an address."""
    api_key: SecretStr
    model: str = ""
    small_model: str = ""


class Host:
    def __init__(
        self,
        profiles: Profiles,
        *,
        vendors: Registry = registry,
        machine: Callable[[], Machine] | None = None,
        supervisor: Supervisor | None = None,
        open_url: Callable[[str], object] = lambda url: webbrowser.open(url),
        environments: Environments | None = None,
        server: str = "",
    ) -> None:
        self.profiles = profiles
        self.server = server.rstrip("/")
        """Where the server is, as this computer reaches it."""
        self.vendors = vendors
        self.machine = machine or ThisMachine()
        self.supervisor = supervisor or Supervisor(Preparer(profiles, vendors, self.machine))
        self.preparer = self.supervisor.preparer
        self.environments = environments or Environments(profiles, self.machine)
        self.awake = Awake(self.machine)
        self.sign_ins = SignIns(self.supervisor, open_url, self.environments)
        self.moves = Moves(self.supervisor)
        self.carrying = Carrying(self.supervisor)
        self.costly = CostlyReadings(profiles.root)
        self._doing: dict[Kind, Callable[[Command, Reply], None]] = {
            Kind.DETECT: self._detect,
            Kind.CANDIDATES: self._candidates,
            Kind.TOOL_INSTALL: self._tool_install,
            Kind.TOOL_UPGRADE: self._tool_upgrade,
            Kind.TOOL_APPLY_ACCOUNT: self._tool_apply_account,
            Kind.TOOL_REVERT_ACCOUNT: self._tool_revert_account,
            Kind.SIGN_IN: self.sign_ins.start,
            Kind.SIGN_IN_PASTE: self.sign_ins.paste,
            Kind.SIGN_IN_CANCEL: self.sign_ins.cancel,
            Kind.SIGN_IN_PACK: self.moves.pack,
            Kind.SIGN_IN_DROP: self.moves.drop,
            Kind.SIGN_IN_BACK: self.moves.back,
            Kind.SIGN_IN_KEY: self.moves.key,
            Kind.SIGN_IN_UNPACK: self.moves.unpack,
            Kind.LAUNCH: self._launch,
            Kind.SWITCH: self._switch,
            Kind.STOP: self._stop,
            Kind.FOCUS: self._focus,
            Kind.VERIFY: self._verify,
            Kind.QUOTA: self._quota,
            Kind.USAGE_READ: self._usage,
            Kind.CONVERSATIONS: self._conversations,
            Kind.ACTION: self._action,
            Kind.FORGET_ACCOUNT: self._forget,
            Kind.FORGET_WINDOW: self._forget_window,
            Kind.KEEP_FOLDER: self._keep_folder,
            Kind.FORGET_FOLDER: self._forget_folder,
            Kind.TOOLKIT_SCAN: self._toolkit,
            Kind.TOOLKIT_APPLY: self._toolkit,
            Kind.PROXY_CHECK: self._proxy_check,
            Kind.CUSTOM_CHECK: self._custom_check,
            Kind.LAST_WORDS: self._last_words,
            **PageCommands(self.environments).all(),
            Kind.CONVERSATION_EXPECT: self.carrying.expect,
            Kind.CONVERSATION_PACK: self.carrying.pack,
            Kind.CONVERSATION_PLACE: self.carrying.place,
            Kind.CONVERSATION_AWAY: self.carrying.away,
        }

    def handle(self, command: Command, reply: Reply) -> None:
        """Do it and answer. Never raises."""
        try:
            self._learn(command.payload.get("custom_tools") or [])
            self._doing[command.kind](command, reply)
        except AlreadyTold:
            pass
        except ToolFailed as exc:
            reply(failure(exc.reason), ok=False, reason=exc.reason)
        except ValidationError:
            log.exception("a command of kind %s could not be read", command.kind)
            self._broken(command, reply, reason("command_unreadable"))
        except Exception:
            log.exception("a command of kind %s failed", command.kind)
            self._broken(command, reply, reason("computer_error"))

    @staticmethod
    def _broken(command: Command, reply: Reply, why: Reason) -> None:
        event(
            why.code, why.text, area="device", level="error", state="failed",
            params=why.params, trace_id=command.trace_id, workspace_id=command.workspace_id,
            detail={"kind": command.kind},
        )  # fmt: skip
        reply(failure(why), ok=False, reason=why)

    def _learn(self, tools_of_the_user: list[Any]) -> None:
        """Tools the user added by a command: this computer knows them only from who asks."""
        system = self.machine().system
        for each in tools_of_the_user:
            self.vendors.add_custom(build(CustomTool.model_validate(each), system))

    def _custom_check(self, command: Command, reply: Reply) -> None:
        """Whether the program is there. It is not started: nobody knows what it would do."""
        machine = self.machine()
        try:
            provider = build(CustomTool.model_validate(command.payload["tool"]), machine.system)
        except CommandUnclear as exc:
            raise ToolFailed(reason(exc.code)) from None
        reply({"ok": True, "path": str(tools.locate(provider, OpenMode.CLI, machine))})

    def begin(self) -> None:
        """After a start: what the last run left behind and nobody can look after any more."""
        self.environments.end_leftovers()
        self.supervisor.tidy(older_than=5.0)

    def end(self) -> None:
        """Windows of official tools go on without us. Pages of accounts do not: their way out ends."""
        self.environments.stop()
        self.awake.stop()

    def stay_awake(self) -> None:
        """After every look at the windows: hold this computer while one of them works, or let it go."""
        self.awake.look(self.supervisor.busiest())

    # ------------------------------------------------------------ what is here

    def _detect(self, command: Command, reply: Reply) -> None:
        if isinstance(self.machine, ThisMachine):
            self.machine.forget()
        machine = self.machine()
        found = self._tools(machine, command)
        reply(
            {
                "tools": [t.model_dump(mode="json") for t in found],
                "terminals": [{"id": t.id, "name": t.name} for t in available(machine)],
                "sign_ins": self._existing(command),
            }
        )

    @property
    def _backups(self) -> Path:
        return self.profiles.root / "backups"

    def _tools(self, machine: Machine, command: Command) -> list[tools.FoundTool]:
        chosen = {str(k): str(v) for k, v in (command.payload.get("tool_paths") or {}).items()}
        return tools.scan(self.vendors.all(), machine, chosen, backups=self._backups)

    def _existing(self, command: Command) -> list[dict[str, Any]]:
        """Who is signed in in the tools' own directories. A tool that does not answer is left out."""
        found: list[dict[str, Any]] = []
        for provider, spec in self._originals(command):
            isolation = provider.isolation
            assert isolation is not None  # noqa: S101 - _originals leaves out the others
            try:
                in_use = self.supervisor.in_use
                with self.preparer.calling(spec, in_use=in_use, timeout=ASK_SECONDS) as call:
                    identity = isolation.identity(call)
            except ToolFailed:
                continue
            if identity is not None:
                found.append(
                    {
                        "provider": provider.id,
                        "email": identity.email,
                        "plan": identity.plan,
                        "identity_hint": identity.hint,
                    }
                )
        return found

    def _originals(self, command: Command) -> list[tuple[Provider, ToolSpec]]:
        """Every tool that has been used on this computer, addressed in its own directory."""
        found: list[tuple[Provider, ToolSpec]] = []
        for provider in self.vendors.all():
            if provider.isolation is None or provider.cli is None:
                continue
            if provider.isolation.original(self.machine()).exists():
                account = {"id": uuid.uuid4(), "provider": provider.id, "existing": True}
                paths = command.payload.get("tool_paths") or {}
                spec = ToolSpec.model_validate({"account": account, "tool_paths": paths})
                found.append((provider, spec))
        return found

    def _candidates(self, command: Command, reply: Reply) -> None:
        """Places a tool may be in; with ``path``, whether that one is right."""
        provider = self.vendors.get(str(command.payload.get("provider")))
        if provider is None:
            raise ToolFailed(reason("tool_unknown"))
        mode = OpenMode(command.payload.get("mode", "cli"))
        path = command.payload.get("path")
        wrong = tools.check(provider, mode, Path(str(path)), self.machine()) if path else None
        if wrong is not None:
            raise ToolFailed(wrong)
        find = tools.app_candidates if mode is OpenMode.DESKTOP else tools.program_candidates
        reply({"ok": True, "candidates": [str(p) for p in find(provider, self.machine())][:20]})

    def _tool_install(self, command: Command, reply: Reply) -> None:
        self._tool_package(command, reply, "install")

    def _tool_upgrade(self, command: Command, reply: Reply) -> None:
        self._tool_package(command, reply, "upgrade")

    def _tool_package(self, command: Command, reply: Reply, action: Literal["install", "upgrade"]) -> None:
        """Install or upgrade an official CLI using only its fixed per-OS command (never shell input)."""
        provider = self.vendors.get(str(command.payload.get("provider")))
        if provider is None or provider.cli is None:
            raise ToolFailed(reason("tool_unknown"))
        machine = self.machine()
        commands = provider.cli.install if action == "install" else provider.cli.upgrade
        argv = commands.get(machine.system)
        if not argv:
            raise ToolFailed(reason(f"tool_{action}_unsupported", tool=provider.descriptor.name))
        installer = machine.find_command(argv[0])
        if installer is None:
            raise ToolFailed(reason("tool_installer_missing", command=argv[0]))
        if action == "upgrade" and (program := self._program(provider, machine, command)) is not None:
            installers = tools.Installers(machine)
            if installers.of(provider, program) != "command":  # a second one would be put next to it
                raise ToolFailed(
                    reason("tool_upgrade_another_way", tool=provider.descriptor.name, command=argv[0])
                )
            if installers.former(provider, program):
                argv = npm.in_place_of(argv)
        try:
            done = subprocess.run(  # noqa: S603 - fixed official package manager argv, never user shell input
                run_command(installer, argv[1:]),
                env=dict(machine.environ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=PACKAGE_SECONDS,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except subprocess.TimeoutExpired:
            why = reason(f"tool_{action}_failed", tool=provider.descriptor.name, exit_code=124)
            reply({"ok": False, "output": "", "error_reason": why.model_dump()}, ok=False)
            return
        except OSError as exc:
            why = reason(f"tool_{action}_failed", tool=provider.descriptor.name, exit_code=1)
            reply(
                {"ok": False, "output": redact(str(exc))[-4000:], "error_reason": why.model_dump()}, ok=False
            )
            return
        raw = (done.stdout + b"\n" + done.stderr).decode(errors="replace").strip()
        output = redact(raw)[-4000:]
        if done.returncode != 0:
            why = reason(f"tool_{action}_failed", tool=provider.descriptor.name, exit_code=done.returncode)
            reply({"ok": False, "output": output, "error_reason": why.model_dump()}, ok=False)
            return
        if isinstance(self.machine, ThisMachine):
            self.machine.forget()
        fresh = self.machine()
        found = self._tools(fresh, command)
        matched = next((t for t in found if t.provider == provider.id and t.mode is OpenMode.CLI), None)
        reply(
            {
                "ok": True,
                "output": output,
                "tools": [t.model_dump(mode="json") for t in found],
                "tool": matched.model_dump(mode="json") if matched else None,
            }
        )

    @staticmethod
    def _program(provider: Provider, machine: Machine, command: Command) -> Path | None:
        """The one that is started on this computer, if there is one."""
        chosen = (command.payload.get("tool_paths") or {}).get(f"{provider.id}:{OpenMode.CLI}")
        try:
            return tools.locate(provider, OpenMode.CLI, machine, chosen)
        except ToolFailed:
            return None

    def _switcher(self, command: Command) -> tuple[Provider, CliApiSwitch]:
        provider = self.vendors.get(str(command.payload.get("provider")))
        if provider is None or provider.cli is None:
            raise ToolFailed(reason("tool_unknown"))
        if provider.cli.api_switch is None:
            raise ToolFailed(reason("tool_switch_unsupported", tool=provider.descriptor.name))
        return provider, provider.cli.api_switch

    def _tool_apply_account(self, command: Command, reply: Reply) -> None:
        """Point the user's own copy of a tool at an API key, or at the gateway of our server."""
        spec = ToolSwitchSpec.model_validate(command.payload)
        provider, switcher = self._switcher(command)
        if spec.protocol not in switcher.protocols:
            raise ToolFailed(reason("tool_switch_unsupported", tool=provider.descriptor.name))
        if switcher.needs_model and not spec.model:
            raise ToolFailed(reason("tool_switch_needs_model", tool=provider.descriptor.name))
        base_url = spec.base_url if spec.gateway is None else self._gateway(spec.gateway)
        if not base_url:
            raise ToolFailed(reason("base_url_invalid"))
        machine, api_key = self.machine(), spec.api_key.get_secret_value()
        try:
            with hiding(api_key):
                written = switcher.point(
                    machine,
                    spec.protocol,
                    base_url,
                    api_key,
                    spec.model or None,
                    self._backups,
                    spec.small_model or None,
                )
        except EditFailed as exc:
            raise ToolFailed(reason(exc.code)) from None
        found = self._tools(machine, command)
        reply(
            {
                "ok": True,
                "config_path": str(written),
                "base_url": base_url,
                "tools": [t.model_dump(mode="json") for t in found],
            }
        )

    def _with_address(self, spec: LaunchSpec) -> LaunchSpec:
        """A window that works with the gateway is told where that is."""
        service = spec.service
        if service is None or service.gateway is None:
            return spec
        found = service.model_copy(update={"base_url": self._gateway(service.gateway)})
        return spec.model_copy(update={"service": found})

    def _gateway(self, at: GatewayAt) -> str:
        """The gateway as this computer reaches it, which is where it reaches the server."""
        if at.only_there and not _is_here(urlsplit(self.server).hostname or ""):
            raise ToolFailed(reason("tool_gateway_only_there"))
        return self.server + at.path if self.server else ""

    def _tool_revert_account(self, command: Command, reply: Reply) -> None:
        """Take our entries out again and put back what stood there before."""
        provider, switcher = self._switcher(command)
        if switcher.revert is None:
            raise ToolFailed(reason("tool_switch_unsupported", tool=provider.descriptor.name))
        machine = self.machine()
        try:
            reverted = switcher.revert(machine, self._backups)
        except EditFailed as exc:
            raise ToolFailed(reason(exc.code)) from None
        found = self._tools(machine, command)
        reply(
            {
                "ok": True,
                "config_path": str(reverted) if reverted else None,
                "tools": [t.model_dump(mode="json") for t in found],
            }
        )

    # ------------------------------------------------------------ windows

    def _last_words(self, command: Command, reply: Reply) -> None:
        reply({"text": self.supervisor.last_words.of(_instance(command))})

    def _launch(self, command: Command, reply: Reply) -> None:
        spec = self._with_address(LaunchSpec.model_validate(command.payload))
        with _trace(command, "computer.window_open"), hiding(_key(spec)):
            record = self.supervisor.start(
                spec, lambda why: reply({"waiting": why.model_dump()}, final=False)
            )
        desktop = self.preparer.provider(record.provider).desktop
        how = desktop.sign_in_hint if desktop is not None else ""
        told = reason(how or "sign_in_in_window") if record.signing_in else None
        reply({"run": record.state(reason=told).model_dump(mode="json")})

    def _switch(self, command: Command, reply: Reply) -> None:
        payload = dict(command.payload)
        paths = payload.pop("tool_paths", None) or {}
        spec = SwitchSpec.model_validate(payload)
        spec.to, spec.back = self._with_address(spec.to), self._with_address(spec.back)
        spec.to.tool_paths = spec.back.tool_paths = paths
        with _trace(command, "computer.window_switch"), hiding(_key(spec.to), _key(spec.back)):
            done = self.supervisor.switch(spec)
        result = _run(done.record) | {"switched": done.account_changed}
        reply(result | ({"reason": done.reason.model_dump()} if done.reason else {}), reason=done.reason)

    def _stop(self, command: Command, reply: Reply) -> None:
        with _trace(command, "computer.window_close"):
            state = self.supervisor.stop(_instance(command))
        reply({"run": state.model_dump(mode="json")}, ok=state.state == "ended", reason=state.reason)

    def _focus(self, command: Command, reply: Reply) -> None:
        record = self.supervisor.running(_instance(command))
        if not bring_to_front(record.process.pid, self.machine().system):
            raise ToolFailed(reason("window_not_raised"))
        reply({"ok": True})

    def _verify(self, command: Command, reply: Reply) -> None:
        state = self.supervisor.verify(LaunchSpec.model_validate(command.payload))
        reply({"run": state.model_dump(mode="json")})

    # ------------------------------------------------------------ reading

    def _quota(self, command: Command, reply: Reply) -> None:
        if "reset" in command.payload:
            resets.use(command, reply, self.preparer, self.supervisor)
            return
        spec = ToolSpec.model_validate(command.payload)
        provider = self.preparer.provider(spec.account.provider)
        if provider.quota is None:
            raise ToolFailed(reason("quota_not_reported", tool=provider.descriptor.name))
        asked = bool(command.payload.get("asked"))
        with self.preparer.calling(spec, in_use=self.supervisor.in_use) as call:
            off = asked and self.costly.known(provider.id, call)
            reading = provider.quota.read(replace(call, asked=asked and not off), utcnow())
            if off:
                why = reason("quota_way_off", tool=provider.descriptor.name)
                reading = reading.model_copy(update={"error": why})
            elif reading.asked_a_model:
                self.costly.note(provider.id, call)
                why = reason("quota_way_off", tool=provider.descriptor.name)
                event(why.code, why.text, params=why.params, area="account", level="warn",
                      trace_id=command.trace_id, workspace_id=command.workspace_id,
                      refs={"account_id": spec.account.id})  # fmt: skip
        result = {"account_id": str(spec.account.id), **reading.model_dump(mode="json")}
        reply(result, ok=reading.error is None, reason=reading.error)

    def _conversations(self, command: Command, reply: Reply) -> None:
        """From the directories all accounts share. A tool that fails does not hide the others."""
        limit = int(command.payload.get("limit") or 50)
        found: list[dict[str, Any]] = []
        for provider, spec in self._originals(command):
            if provider.conversations is None:
                continue
            try:
                in_use = self.supervisor.in_use
                with self.preparer.calling(spec, in_use=in_use, timeout=ASK_SECONDS) as call:
                    recent = provider.conversations.recent(call, limit)
            except ToolFailed:
                continue
            found += [{"provider": provider.id, **c.model_dump(mode="json")} for c in recent]
        reply({"ok": True, "conversations": found})

    def _usage(self, command: Command, reply: Reply) -> None:
        spec = UsageSpec.model_validate(command.payload)
        provider = self.preparer.provider(spec.provider)
        isolation = provider.isolation
        if provider.usage is None or isolation is None:
            raise ToolFailed(reason("tool_unknown"))
        home = isolation.original(self.machine())
        if spec.account_id is not None:
            own = self.profiles.find("account", str(spec.account_id))
            shared = own is not None and any(
                (own / s.name).is_symlink() or (own / s.name).is_junction()
                for s in isolation.shared
                if s.group == "history" and s.kind == "dir"
            )
            if own is None or shared:  # what it writes is already in the original directory
                reply({"ok": True, "batch": None, "records": [], "more": False})
                return
            home = own
        file = self.profiles.run / f"usage-{provider.id}-{spec.account_id or 'original'}.json"
        reply(_next_usage(provider.usage, home, file, spec))

    def _action(self, command: Command, reply: Reply) -> None:
        spec = ActionSpec.model_validate(command.payload)
        provider = self.preparer.provider(spec.account.provider)
        action = provider.action(spec.name)
        if action is None or action.where != "device":
            raise ToolFailed(reason("tool_unknown"))
        model = provider.options_model
        options = model.model_validate(spec.account.options) if model else None
        with self.preparer.calling(spec, in_use=self.supervisor.in_use) as call:
            done = action.run(ActionContext(options=options, call=call))
        reply(done.model_dump(mode="json"), ok=done.ok, reason=done.reason)

    # ------------------------------------------------------------ removing

    def _forget(self, command: Command, reply: Reply) -> None:
        """The account was removed: its directory goes, with the sign-in that only it had. A window that
        still works with it is closed first, in the way that lets the tool save: the account is gone for
        good, and leaving its sign-in behind because of a window would be worse than closing that."""
        account_id = str(uuid.UUID(str(command.payload["account_id"])))
        home = self.profiles.find("account", account_id)
        if home is not None:
            self.supervisor.close_all_of(home)
            if self.supervisor.in_use(home):
                raise ToolFailed(reason("account_in_use"))
        with _trace(command, "computer.account_forget"):
            self.profiles.remove("account", account_id)
            for key in list(self.profiles.all("window")):
                if key.endswith(window_key("", account_id)):
                    self.profiles.remove("window", key)
        reply({"ok": True})

    def _forget_window(self, command: Command, reply: Reply) -> None:
        instance_id = str(_instance(command))
        for key in list(self.profiles.all("window")):
            if key.startswith(window_key(instance_id, "")):
                self.profiles.remove("window", key)
        reply({"ok": True})

    def _keep_folder(self, command: Command, reply: Reply) -> None:
        with _trace(command, "computer.folder_keep"):
            kept = self.supervisor.keep_folder(_instance(command), str(command.payload["path"]))
        reply({"path": str(kept)})

    def _forget_folder(self, command: Command, reply: Reply) -> None:
        with _trace(command, "computer.folder_forget"):
            self.supervisor.forget_folder(_instance(command))
        reply({"ok": True})

    # ------------------------------------------------------------ done by other modules' code

    def _toolkit(self, command: Command, reply: Reply) -> None:
        from thingprism.integrations.toolkit import device

        machine = self.machine()
        if (wanted := command.payload.get("cc_switch")) is not None:
            reply({"cc_switch": kept_services.told(machine.home, self.vendors.all(), wanted)})
            return
        run = device.scan if command.kind is Kind.TOOLKIT_SCAN else device.apply
        reply(run(machine.home, self.vendors.all(), command.payload, machine.environ))

    def _proxy_check(self, command: Command, reply: Reply) -> None:
        from thingprism.integrations.proxies import device

        reply(device.check(command.payload))

    def screen(self, run_id: uuid.UUID) -> ScreenId | None:
        """The screen of a window that runs in a terminal of ours."""
        return screens.find(self.profiles.run, run_id)

    # ------------------------------------------------------------ what happens by itself

    def look(self) -> list[RunState]:
        """Windows that changed since the last look. For one caller: the changes are told once."""
        return self.supervisor.look()

    def runs(self) -> list[RunState]:
        return self.supervisor.all()


def _next_usage(reader: Usage, home: Path, file: Path, spec: UsageSpec) -> dict[str, Any]:
    """The next batch. How far reading got is kept here, on the computer that has the files, and moves
    on only when the server has said that it took the batch in."""
    saved = read_json(file)
    saved = saved if isinstance(saved, dict) else {}
    cursor = saved.get("cursor") or {}
    if spec.ack is not None and spec.ack == saved.get("batch"):
        cursor = saved.get("next") or {}
    batch = reader.read(home, cursor, spec.limit)
    number = uuid.uuid4().hex
    write_json(file, {"cursor": cursor, "batch": number, "next": batch.cursor}, mode=0o600)
    records = [r.model_dump(mode="json") for r in batch.records]
    return {"ok": True, "batch": number, "records": records, "more": batch.more}


def failure(why: Reason) -> dict[str, Any]:
    """In a shape every kind of answer can be read from."""
    told = why.model_dump()
    return {
        "ok": False, "state": "failed", "reason": told, "error": told, "windows": [], "source": "device",
        "observed_at": utcnow().isoformat(),
    }  # fmt: skip


def _instance(command: Command) -> uuid.UUID:
    return uuid.UUID(str(command.payload["instance_id"]))


def _key(spec: LaunchSpec) -> str | None:
    return spec.service.api_key if spec.service is not None else None


def _trace(command: Command, name: str) -> AbstractContextManager[Trace]:
    """A part of the action the server began."""
    return trace(name, reason(name).text, trace_id=command.trace_id, workspace_id=command.workspace_id)


def _run(record: Record) -> dict[str, Any]:
    return {"run": record.state().model_dump(mode="json")}
